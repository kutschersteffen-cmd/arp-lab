"""Network wall for the `node` backend (spec hardened-execution-sandbox, D12 and Phase 1.3).

Node 22's permission model has no network permission, so Tier B's Node worker is started through this launcher:
    python3 -I -S no_net.py <node> <node args...>
It sets PR_SET_NO_NEW_PRIVS, installs a seccomp-BPF filter (no root needed) that answers EPERM to socket creation,
io_uring, signals or tracing aimed at other processes, and priority, scheduling, resource-limit or memory-placement
changes of other processes (renicing the proxy), then execve()s <node> with an empty environment. The
kernel keeps the filter across execve and for every descendant. Where the filter cannot be installed it prints
`seccomp unavailable: <reason>` to stderr and exits 3 without starting Node; the proxy then turns Tier B off.
Stdlib only.
"""

import ctypes
import os
import struct
import sys

EPERM = 1
PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
RET_KILL_PROCESS = 0x80000000
RET_ERRNO = 0x00050000 | EPERM
RET_ALLOW = 0x7FFF0000
LD_ABS = 0x20  # BPF_LD | BPF_W | BPF_ABS
JEQ = 0x15  # BPF_JMP | BPF_JEQ | BPF_K
JGE = 0x35  # BPF_JMP | BPF_JGE | BPF_K
RET = 0x06  # BPF_RET | BPF_K
NR, ARCH = 0, 4  # offsets in struct seccomp_data; args[i] at 16 + 8 * i (little endian: low word first)
X32_BIT = 0x40000000

# AUDIT_ARCH value, refused syscall numbers, tgkill's number, and syscalls allowed only when their pid argument
# (index) is 0 or this process.
ARCHES = {
    "x86_64": (0xC000003E, {
        "socket": 41, "socketpair": 53, "io_uring_setup": 425, "kill": 62, "tkill": 200, "rt_sigqueueinfo": 129,
        "rt_tgsigqueueinfo": 297, "ptrace": 101, "process_vm_readv": 310, "process_vm_writev": 311,
        "pidfd_open": 434, "pidfd_send_signal": 424, "pidfd_getfd": 438, "setpriority": 141, "ioprio_set": 251}, 234,
        {"sched_setparam": (142, 0), "sched_setscheduler": (144, 0), "sched_setaffinity": (203, 0),
         "sched_setattr": (314, 0), "prlimit64": (302, 0), "migrate_pages": (256, 0), "move_pages": (279, 0)}),
    "aarch64": (0xC00000B7, {
        "socket": 198, "socketpair": 199, "io_uring_setup": 425, "kill": 129, "tkill": 130, "rt_sigqueueinfo": 138,
        "rt_tgsigqueueinfo": 240, "ptrace": 117, "process_vm_readv": 270, "process_vm_writev": 271,
        "pidfd_open": 434, "pidfd_send_signal": 424, "pidfd_getfd": 438, "setpriority": 140, "ioprio_set": 30}, 131,
        {"sched_setparam": (118, 0), "sched_setscheduler": (119, 0), "sched_setaffinity": (122, 0),
         "sched_setattr": (274, 0), "prlimit64": (261, 0), "migrate_pages": (238, 0), "move_pages": (239, 0)}),
}


def _op(code, k, jt=0, jf=0):
    return struct.pack("HBBI", code, jt, jf, k)


def program(machine, pid):
    """The filter as packed sock_filter instructions."""
    audit_arch, refused, tgkill, own = ARCHES[machine]
    ops = [_op(LD_ABS, ARCH), _op(JEQ, audit_arch, jt=1), _op(RET, RET_KILL_PROCESS), _op(LD_ABS, NR)]
    if machine == "x86_64":  # x32 ABI syscalls carry the same AUDIT_ARCH with bit 30 set
        ops += [_op(JGE, X32_BIT, jf=1), _op(RET, RET_ERRNO)]
    for nr in sorted(refused.values()):
        ops += [_op(JEQ, nr, jf=1), _op(RET, RET_ERRNO)]
    for nr, arg in sorted(own.values()):  # pid argument 0 (the caller) or this process, else EPERM
        lo, hi = 16 + 8 * arg, 20 + 8 * arg
        ops += [
            _op(JEQ, nr, jf=7),
            _op(LD_ABS, hi), _op(JEQ, 0, jf=3),
            _op(LD_ABS, lo), _op(JEQ, 0, jt=2), _op(JEQ, pid, jt=1),
            _op(RET, RET_ERRNO),
            _op(RET, RET_ALLOW),
        ]
    # tgkill only at this process (execve keeps the pid), so Node can still signal its own threads.
    ops += [
        _op(JEQ, tgkill, jf=5),
        _op(LD_ABS, 20), _op(JEQ, 0, jf=2),
        _op(LD_ABS, 16), _op(JEQ, pid, jt=1),
        _op(RET, RET_ERRNO),
        _op(RET, RET_ALLOW),
    ]
    return b"".join(ops)


def _fail(reason):
    print(f"seccomp unavailable: {reason}", file=sys.stderr, flush=True)
    sys.exit(3)


def install():
    if not sys.platform.startswith("linux"):
        _fail("not Linux")
    try:
        prctl = ctypes.CDLL(None, use_errno=True).prctl
    except (OSError, AttributeError):
        _fail("not Linux")
    machine = os.uname().machine
    if machine not in ARCHES:
        _fail(f"unsupported architecture {machine}")
    code = program(machine, os.getpid())
    buf = ctypes.create_string_buffer(code, len(code))

    class SockFprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    prog = SockFprog(len(code) // 8, ctypes.cast(buf, ctypes.c_void_p))
    prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    if prctl(PR_SET_NO_NEW_PRIVS, 1, None, 0, 0) != 0:
        _fail(os.strerror(ctypes.get_errno()))
    if prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(prog), 0, 0) != 0:
        _fail(os.strerror(ctypes.get_errno()))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: no_net.py <program> [args...]", file=sys.stderr)
        sys.exit(2)
    install()
    os.execve(sys.argv[1], sys.argv[1:], {})
