# Third-Party Notice

`ponytail`, `ponytail-review` and `ponytail-audit` are unmodified copies of the skills of
[DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (commit `ebd8654`, 2026-11-22),
MIT license, copyright (c) 2026 DietrichGebert. The license text is in `LICENSE` next to this file.

They are copied into `.claude/skills/` so that project-thread and factory sessions, which start outside
the repo and never run the plugin hook, can load them as `/ponytail`, `/ponytail-review` and
`/ponytail-audit`. Where the plugin is installed too (`.claude/settings.json`), the same skills also exist
as `/ponytail:ponytail` and so on; both are the same text.

To update: re-copy the three `SKILL.md` files from upstream and change the commit above. Do not edit them here.
