-- Frozen Alembic 0001 baseline: schema of main dfac3cd167e74a3ca9999e7d8cbda3a3d9bc4e88 after `alembic upgrade 0001_baseline`, dumped with pg_dump (PostgreSQL) 16.15. The 8 CHECK constraints pg_dump prints as `= ANY ((ARRAY[..])::text[])` are written as `IN (..)`, so the schema after `arp db upgrade` dumps identically to the old path. Never edit; schema changes are new revisions.
--
-- PostgreSQL database dump
--

-- Dumped from database version 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)
-- Dumped by pg_dump version 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)

--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

--
-- Name: citation_role; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.citation_role AS ENUM (
    'primary',
    'corroborating',
    'alternative'
);

--
-- Name: data_source_kind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.data_source_kind AS ENUM (
    'api',
    'file'
);

--
-- Name: decision_kind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.decision_kind AS ENUM (
    'approve',
    'edit',
    'correct',
    'reject',
    'escalate',
    'hold'
);

--
-- Name: fact_status; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.fact_status AS ENUM (
    'auto_accepted',
    'approved',
    'edited',
    'pending_review',
    'held'
);

--
-- Name: field_kind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.field_kind AS ENUM (
    'extracted',
    'provider'
);

--
-- Name: item_state; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.item_state AS ENUM (
    'pending',
    'first_done',
    'second_done',
    'disagreed',
    'final'
);

--
-- Name: licence; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.licence AS ENUM (
    'internal_only',
    'redistributable'
);

--
-- Name: load_status; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.load_status AS ENUM (
    'fetched',
    'ingested',
    'failed'
);

--
-- Name: route; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.route AS ENUM (
    'auto_accept',
    'review',
    'hold'
);

--
-- Name: run_status; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.run_status AS ENUM (
    'pending',
    'running',
    'completed',
    'partially_completed',
    'failed',
    'cancelled'
);

--
-- Name: source_kind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.source_kind AS ENUM (
    'extraction',
    'provider',
    'xbrl',
    'manual'
);

--
-- Name: value_state; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.value_state AS ENUM (
    'found',
    'zero',
    'not_found',
    'not_applicable'
);

--
-- Name: agent_artifacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_artifacts (
    artifact_id text NOT NULL,
    exploration_id uuid,
    turn_index integer NOT NULL,
    sandbox_tier text NOT NULL,
    kind text NOT NULL,
    payload_json jsonb NOT NULL,
    summary_json jsonb NOT NULL,
    provenance_json jsonb NOT NULL,
    row_count integer,
    byte_size integer NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone NOT NULL
);

--
-- Name: agent_asks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_asks (
    id text NOT NULL,
    thread_id text NOT NULL,
    question text NOT NULL,
    standalone_question text,
    tool text,
    response jsonb,
    error text,
    asked_by text NOT NULL,
    created_at timestamp with time zone NOT NULL
);

--
-- Name: agent_board_blocks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_board_blocks (
    id text NOT NULL,
    thread_kind text NOT NULL,
    thread_id text NOT NULL,
    "position" integer NOT NULL,
    kind text NOT NULL,
    title text NOT NULL,
    source jsonb NOT NULL,
    version integer NOT NULL,
    origin text NOT NULL,
    unverified jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

--
-- Name: agent_board_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_board_versions (
    block_id text NOT NULL,
    version integer NOT NULL,
    kind text NOT NULL,
    title text NOT NULL,
    source jsonb NOT NULL,
    origin text NOT NULL,
    unverified jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL
);

--
-- Name: agent_explorations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_explorations (
    id uuid NOT NULL,
    question text NOT NULL,
    code text NOT NULL,
    status text NOT NULL,
    result jsonb,
    error text,
    tool_calls jsonb NOT NULL,
    model text,
    cost_usd numeric DEFAULT '0'::numeric NOT NULL,
    created_at timestamp with time zone NOT NULL,
    accepted_by text,
    accepted_at timestamp with time zone,
    source_ask_id text,
    miniapp_html text,
    miniapp_asks jsonb,
    final_artifact_id text,
    turns_json jsonb,
    narrative text,
    narrative_unverified jsonb,
    breach text
);

--
-- Name: app_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.app_documents (
    namespace text NOT NULL,
    doc_key text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: assessment_handoffs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_handoffs (
    handoff_id character varying NOT NULL,
    project_id character varying NOT NULL,
    assessment_id character varying NOT NULL,
    kind character varying NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: assessment_issuer_scores; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_issuer_scores (
    assessment_id character varying NOT NULL,
    issuer_ref character varying NOT NULL,
    project_id character varying NOT NULL,
    payload jsonb NOT NULL,
    override jsonb
);

--
-- Name: assessment_projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_projects (
    project_id character varying NOT NULL,
    name text NOT NULL,
    theme character varying NOT NULL,
    created_by character varying,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: assessment_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_snapshots (
    assessment_id character varying NOT NULL,
    project_id character varying NOT NULL,
    scorecard_id character varying NOT NULL,
    scorecard_version integer NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: backbone_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.backbone_codes (
    scheme text NOT NULL,
    code text NOT NULL,
    label text NOT NULL,
    level smallint NOT NULL,
    parent_code text,
    source text NOT NULL,
    CONSTRAINT ck_backbone_codes_scheme CHECK ((scheme = ANY (ARRAY['NACE2.1'::text, 'CPA2.1'::text, 'HS2022'::text, 'CN2026'::text, 'EXIOBASE3'::text])))
);

--
-- Name: backbone_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.backbone_links (
    from_scheme text NOT NULL,
    from_code text NOT NULL,
    to_scheme text NOT NULL,
    to_code text NOT NULL,
    kind text NOT NULL,
    source text NOT NULL,
    CONSTRAINT ck_backbone_links_kind CHECK ((kind = ANY (ARRAY['corresponds'::text, 'refines'::text])))
);

--
-- Name: barrier_cell_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_cell_assessments (
    project_id character varying NOT NULL,
    code character varying NOT NULL,
    region character varying NOT NULL,
    live jsonb,
    proposed jsonb,
    history jsonb NOT NULL
);

--
-- Name: barrier_choices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_choices (
    id bigint NOT NULL,
    code text NOT NULL,
    region text NOT NULL,
    fact text NOT NULL,
    fact_id text NOT NULL,
    reason text NOT NULL,
    value_ids jsonb NOT NULL,
    chosen_by text NOT NULL,
    chosen_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: barrier_choices_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.barrier_choices ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.barrier_choices_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: barrier_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_documents (
    id bigint NOT NULL,
    title text NOT NULL,
    publisher text NOT NULL,
    as_of date NOT NULL,
    tier text NOT NULL,
    filename text,
    content_key text NOT NULL,
    page_texts jsonb NOT NULL,
    uploaded_by text NOT NULL,
    uploaded_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: barrier_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.barrier_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.barrier_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: barrier_extractions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_extractions (
    id bigint NOT NULL,
    code text NOT NULL,
    region text NOT NULL,
    fact text NOT NULL,
    source_document_id bigint NOT NULL,
    fingerprint text NOT NULL,
    found boolean NOT NULL,
    value jsonb,
    unit text,
    quote text,
    grounded boolean,
    page integer,
    locator text,
    as_of date,
    run_id text NOT NULL,
    extracted_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: barrier_extractions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.barrier_extractions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.barrier_extractions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: barrier_facts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_facts (
    id bigint NOT NULL,
    code text NOT NULL,
    region text NOT NULL,
    fact text NOT NULL,
    value jsonb,
    unit text,
    quote text NOT NULL,
    page integer,
    locator text,
    source_key text,
    document_id bigint,
    entered_by text NOT NULL,
    entered_at timestamp with time zone DEFAULT now() NOT NULL,
    machine_checked boolean NOT NULL
);

--
-- Name: barrier_facts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.barrier_facts ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.barrier_facts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: barrier_source_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.barrier_source_documents (
    id bigint NOT NULL,
    source_key text NOT NULL,
    url text NOT NULL,
    title text NOT NULL,
    publisher text NOT NULL,
    tier text NOT NULL,
    as_of date NOT NULL,
    content_key text NOT NULL,
    content_type text NOT NULL,
    page_texts jsonb NOT NULL,
    html boolean NOT NULL,
    fetched_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: barrier_source_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.barrier_source_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.barrier_source_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: bom_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bom_lines (
    line_id character varying NOT NULL,
    bom_id character varying NOT NULL,
    "position" integer NOT NULL,
    kind character varying NOT NULL,
    component text,
    component_node_id character varying,
    low numeric,
    central numeric,
    high numeric,
    unit text NOT NULL,
    year integer NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    source jsonb NOT NULL,
    status character varying DEFAULT 'proposed'::character varying NOT NULL,
    proposed_by character varying,
    proposed_at timestamp with time zone DEFAULT now() NOT NULL,
    reviewed_by character varying,
    reviewed_at timestamp with time zone,
    review_reason text,
    CONSTRAINT ck_bom_lines_kind CHECK ((kind IN ('capex', 'material', 'cost_share'))),
    CONSTRAINT ck_bom_lines_number CHECK (((low IS NOT NULL) OR (central IS NOT NULL) OR (high IS NOT NULL))),
    CONSTRAINT ck_bom_lines_order CHECK ((((low IS NULL) OR (central IS NULL) OR (low <= central)) AND ((central IS NULL) OR (high IS NULL) OR (central <= high)) AND ((low IS NULL) OR (high IS NULL) OR (low <= high)))),
    CONSTRAINT ck_bom_lines_status CHECK ((status IN ('proposed', 'approved', 'rejected')))
);

--
-- Name: boms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.boms (
    bom_id character varying NOT NULL,
    taxonomy_id character varying NOT NULL,
    taxonomy_version integer NOT NULL,
    node_id character varying NOT NULL,
    label text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying
);

--
-- Name: chunk_embeddings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.chunk_embeddings (
    chunk_id character varying NOT NULL,
    embed_model character varying NOT NULL,
    embedding public.vector
);

--
-- Name: companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.companies (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name text NOT NULL,
    country text,
    sector text,
    isic_code text,
    fiscal_year_end character varying(5),
    regimes text[] DEFAULT '{}'::text[] NOT NULL,
    is_restricted boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_companies_fiscal_year_end CHECK (((fiscal_year_end)::text ~ '^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$'::text))
);

--
-- Name: company_classifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_classifications (
    id bigint NOT NULL,
    company_id uuid NOT NULL,
    scheme text NOT NULL,
    code text NOT NULL,
    share_pct numeric,
    basis text NOT NULL,
    source text NOT NULL,
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date,
    CONSTRAINT ck_company_classifications_basis CHECK ((basis = ANY (ARRAY['reported'::text, 'mapped'::text, 'inferred'::text]))),
    CONSTRAINT ck_company_classifications_scheme CHECK ((scheme = ANY (ARRAY['NACE2'::text, 'NACE2.1'::text, 'ISIC4'::text, 'ISIC5'::text, 'NAICS2022'::text, 'SIC'::text, 'GICS'::text, 'HS2022'::text, 'CPA2.1'::text]))),
    CONSTRAINT ck_company_classifications_share CHECK (((share_pct > (0)::numeric) AND (share_pct <= (100)::numeric)))
);

--
-- Name: company_classifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.company_classifications ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.company_classifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: company_facts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_facts (
    id bigint NOT NULL,
    company_id uuid NOT NULL,
    field_id text NOT NULL,
    period_end date,
    basis text DEFAULT ''::text NOT NULL,
    value jsonb,
    canonical_value numeric,
    canonical_unit text,
    status public.fact_status NOT NULL,
    observation_id bigint NOT NULL,
    decision_id bigint,
    conflicting_sources boolean DEFAULT false NOT NULL,
    valid_from timestamp with time zone DEFAULT now() NOT NULL,
    valid_to timestamp with time zone,
    superseded_by bigint
);

--
-- Name: company_facts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.company_facts ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.company_facts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: company_identifiers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_identifiers (
    id bigint NOT NULL,
    company_id uuid NOT NULL,
    scheme text NOT NULL,
    value text NOT NULL,
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date,
    CONSTRAINT ck_company_identifiers_scheme CHECK ((scheme ~ '^[A-Z][A-Z0-9_]*$'::text))
);

--
-- Name: company_identifiers_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.company_identifiers ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.company_identifiers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: company_inputs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_inputs (
    project_id character varying NOT NULL,
    issuer_ref character varying NOT NULL,
    payload jsonb NOT NULL,
    updated_by character varying,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: company_relations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_relations (
    id bigint NOT NULL,
    subject_id uuid NOT NULL,
    object_id uuid NOT NULL,
    kind text NOT NULL,
    share_pct numeric,
    source text NOT NULL,
    source_doc text,
    quote text,
    grounded boolean DEFAULT false NOT NULL,
    effective_date date NOT NULL,
    published_at date NOT NULL,
    CONSTRAINT ck_company_relations_distinct CHECK ((subject_id <> object_id)),
    CONSTRAINT ck_company_relations_kind CHECK ((kind = ANY (ARRAY['parent_of'::text, 'supplier_of'::text, 'ppa_supplier_of'::text]))),
    CONSTRAINT ck_company_relations_share CHECK (((share_pct > (0)::numeric) AND (share_pct <= (100)::numeric)))
);

--
-- Name: company_relations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.company_relations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.company_relations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: custom_argus_presets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_argus_presets (
    schema_id character varying NOT NULL,
    project_id character varying NOT NULL,
    schema_jsonb jsonb NOT NULL,
    published_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: data_schema_fields; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.data_schema_fields (
    id bigint NOT NULL,
    schema_id text NOT NULL,
    schema_version integer NOT NULL,
    field_id text NOT NULL,
    field_version integer NOT NULL
);

--
-- Name: data_schema_fields_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.data_schema_fields ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.data_schema_fields_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: data_schemas; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.data_schemas (
    schema_id text NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    released_at timestamp with time zone,
    released_by text,
    release_flag boolean DEFAULT false NOT NULL,
    saved_at timestamp with time zone,
    body jsonb
);

--
-- Name: data_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.data_sources (
    source_id bigint NOT NULL,
    slug text NOT NULL,
    name text NOT NULL,
    kind public.data_source_kind NOT NULL,
    licence public.licence NOT NULL,
    id_scheme text
);

--
-- Name: data_sources_source_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.data_sources ALTER COLUMN source_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.data_sources_source_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: desk_chats; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.desk_chats (
    id bigint NOT NULL,
    owner_id text NOT NULL,
    title text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: desk_chats_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.desk_chats ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.desk_chats_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: desk_scope; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.desk_scope (
    id bigint NOT NULL,
    chat_id bigint NOT NULL,
    kind text NOT NULL,
    ref text NOT NULL,
    label text NOT NULL
);

--
-- Name: desk_scope_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.desk_scope ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.desk_scope_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: desk_turns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.desk_turns (
    id bigint NOT NULL,
    chat_id bigint NOT NULL,
    user_id text NOT NULL,
    question text NOT NULL,
    mode text NOT NULL,
    status text NOT NULL,
    stages jsonb NOT NULL,
    sources jsonb NOT NULL,
    answer jsonb,
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone
);

--
-- Name: desk_turns_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.desk_turns ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.desk_turns_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: desk_uploads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.desk_uploads (
    id bigint NOT NULL,
    chat_id bigint NOT NULL,
    owner_id text NOT NULL,
    filename text NOT NULL,
    stored_path text NOT NULL,
    size_bytes bigint NOT NULL,
    sha256 text NOT NULL,
    status text DEFAULT 'reading'::text NOT NULL,
    error text,
    full_text text,
    page_breaks jsonb DEFAULT '[]'::jsonb NOT NULL,
    detected_company_id text,
    detection text DEFAULT 'none'::text NOT NULL,
    saved_company_id text,
    saved_doc_type text,
    saved_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: desk_uploads_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.desk_uploads ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.desk_uploads_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: document_chunks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_chunks (
    chunk_id character varying NOT NULL,
    doc_id character varying NOT NULL,
    company_id character varying NOT NULL,
    doc_type character varying NOT NULL,
    content_key character varying NOT NULL,
    parser_version character varying NOT NULL,
    chunker_version character varying NOT NULL,
    section_id character varying NOT NULL,
    char_start integer NOT NULL,
    char_end integer NOT NULL,
    page integer NOT NULL,
    token_count integer NOT NULL,
    text text NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, text)) STORED
);

--
-- Name: document_sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_sections (
    section_id character varying NOT NULL,
    content_key character varying NOT NULL,
    parser_version character varying NOT NULL,
    ordinal integer NOT NULL,
    heading text NOT NULL,
    heading_path jsonb NOT NULL,
    role text NOT NULL,
    level integer NOT NULL,
    kind character varying NOT NULL,
    char_start integer NOT NULL,
    char_end integer NOT NULL,
    page_start integer NOT NULL,
    page_end integer NOT NULL,
    CONSTRAINT ck_document_sections_kind CHECK ((kind IN ('text', 'table')))
);

--
-- Name: documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.documents (
    doc_id text NOT NULL,
    company_id uuid NOT NULL,
    universe_id text,
    doc_type text NOT NULL,
    title text NOT NULL,
    content_key text NOT NULL,
    storage_uri text,
    source_url text,
    local_path text,
    published_at date,
    family_id text,
    version integer,
    supersedes text,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    identity_confidence double precision,
    identity_review boolean
);

--
-- Name: fact_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fact_events (
    event_id integer NOT NULL,
    event_type character varying NOT NULL,
    fact_id character varying NOT NULL,
    issuer_key character varying NOT NULL,
    field_id character varying NOT NULL,
    period_end character varying NOT NULL,
    basis character varying NOT NULL,
    release_id character varying NOT NULL,
    at character varying NOT NULL,
    company_id uuid
);

--
-- Name: fact_events_event_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.fact_events_event_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: fact_events_event_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.fact_events_event_id_seq OWNED BY public.fact_events.event_id;

--
-- Name: field_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.field_definitions (
    field_id text NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    data_type text NOT NULL,
    unit text,
    definition jsonb NOT NULL,
    effective_from date DEFAULT CURRENT_DATE NOT NULL,
    released_at timestamp with time zone,
    quality jsonb
);

--
-- Name: field_observations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.field_observations (
    id bigint NOT NULL,
    company_id uuid NOT NULL,
    field_id text NOT NULL,
    field_version integer NOT NULL,
    source_kind public.source_kind NOT NULL,
    run_id text,
    source_id bigint,
    load_id bigint,
    period_start date,
    period_end date,
    basis text DEFAULT ''::text NOT NULL,
    value jsonb,
    value_state public.value_state NOT NULL,
    unit text,
    canonical_value numeric,
    canonical_unit text,
    scale_applied double precision,
    fx_rate double precision,
    confidence double precision,
    checks jsonb,
    route public.route,
    method text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: field_observations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.field_observations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.field_observations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: fields; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fields (
    field_id text NOT NULL,
    kind public.field_kind NOT NULL,
    source_id bigint,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    retired_at timestamp with time zone,
    CONSTRAINT ck_fields_field_id CHECK ((field_id ~ '^([a-z][a-z0-9_]*|prov:[a-z0-9_]+:[a-z0-9_]+|theme:[^:[:space:]]+|vote:[^:[:space:]]+:[^:[:space:]]+)$'::text))
);

--
-- Name: holdings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.holdings (
    id integer NOT NULL,
    kind character varying DEFAULT 'portfolio'::character varying NOT NULL,
    portfolio_id character varying NOT NULL,
    security_id character varying NOT NULL,
    as_of_date character varying NOT NULL,
    isin character varying,
    issuer_key character varying,
    issuer_scheme character varying,
    source character varying,
    source_ref character varying,
    currency character varying,
    quantity double precision,
    price double precision,
    market_value double precision,
    fx_rate_to_eur double precision,
    market_value_eur double precision,
    shares double precision,
    free_float double precision,
    weight_pct double precision,
    company_id uuid
);

--
-- Name: holdings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.holdings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: holdings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.holdings_id_seq OWNED BY public.holdings.id;

--
-- Name: legacy_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.legacy_companies (
    company_id character varying NOT NULL,
    name character varying NOT NULL,
    ticker character varying,
    website character varying,
    cik character varying,
    country character varying,
    sector character varying,
    isic_code character varying,
    nace_code character varying,
    nace_rev character varying,
    gics_code character varying
);

--
-- Name: portfolios; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.portfolios (
    portfolio_id character varying NOT NULL,
    name character varying NOT NULL,
    tags character varying[] NOT NULL
);

--
-- Name: project_barrier_criteria; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_barrier_criteria (
    project_id character varying NOT NULL,
    code character varying NOT NULL,
    live jsonb,
    proposed jsonb,
    history jsonb NOT NULL
);

--
-- Name: project_benchmarks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_benchmarks (
    project_id character varying NOT NULL,
    sector character varying NOT NULL,
    live jsonb,
    proposed jsonb,
    history jsonb NOT NULL
);

--
-- Name: project_indicators; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_indicators (
    project_id character varying NOT NULL,
    indicator_id character varying NOT NULL,
    live jsonb,
    proposed jsonb,
    history jsonb NOT NULL
);

--
-- Name: provider_metric_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.provider_metric_codes (
    id bigint NOT NULL,
    source_id bigint NOT NULL,
    provider_code text NOT NULL,
    field_id text NOT NULL
);

--
-- Name: provider_metric_codes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.provider_metric_codes ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.provider_metric_codes_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: published_facts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.published_facts (
    fact_id character varying NOT NULL,
    issuer_key character varying NOT NULL,
    issuer_scheme character varying NOT NULL,
    field_id character varying NOT NULL,
    period_end character varying NOT NULL,
    basis character varying NOT NULL,
    value jsonb NOT NULL,
    unit character varying,
    canonical_value double precision,
    canonical_unit character varying,
    state character varying NOT NULL,
    citation jsonb NOT NULL,
    source_run_id character varying NOT NULL,
    observed_at character varying NOT NULL,
    item_key character varying NOT NULL,
    restated boolean NOT NULL,
    restated_by_doc_id character varying,
    version integer NOT NULL,
    valid_from character varying NOT NULL,
    valid_to character varying,
    superseded_by character varying,
    reconfirmed_at character varying,
    release_id character varying NOT NULL,
    restored_from character varying,
    company_id uuid
);

--
-- Name: refine_turns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.refine_turns (
    id bigint NOT NULL,
    kind text NOT NULL,
    doc_id text NOT NULL,
    user_id text NOT NULL,
    message text NOT NULL,
    ops jsonb DEFAULT '[]'::jsonb NOT NULL,
    before jsonb DEFAULT '{}'::jsonb NOT NULL,
    after jsonb DEFAULT '{}'::jsonb NOT NULL,
    status text NOT NULL,
    done integer DEFAULT 0 NOT NULL,
    total integer DEFAULT 0 NOT NULL,
    result jsonb DEFAULT '{}'::jsonb NOT NULL,
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now(),
    undone_at timestamp with time zone
);

--
-- Name: refine_turns_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.refine_turns ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.refine_turns_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: releases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.releases (
    release_id character varying NOT NULL,
    doc_id character varying NOT NULL,
    content_key character varying NOT NULL,
    storage_uri character varying NOT NULL,
    issuer_key character varying NOT NULL,
    issuer_scheme character varying NOT NULL,
    run_id character varying NOT NULL,
    published_at character varying NOT NULL,
    published_by character varying NOT NULL,
    published_by_role character varying NOT NULL,
    withdrawn_at character varying,
    withdrawal_reason character varying,
    withdrawn_by character varying,
    company_id uuid
);

--
-- Name: research_plan_calls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.research_plan_calls (
    plan_id text NOT NULL,
    seq integer NOT NULL,
    kind text NOT NULL,
    params jsonb NOT NULL,
    status text NOT NULL,
    run_id text,
    result_ref text,
    result jsonb,
    started_at timestamp with time zone NOT NULL,
    attempt integer DEFAULT 1 NOT NULL
);

--
-- Name: research_plan_templates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.research_plan_templates (
    name text NOT NULL,
    version integer NOT NULL,
    script text NOT NULL,
    source_plan_id text NOT NULL,
    created_by text,
    created_at timestamp with time zone NOT NULL
);

--
-- Name: research_plans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.research_plans (
    id text NOT NULL,
    brief text NOT NULL,
    script text NOT NULL,
    dry_run jsonb NOT NULL,
    status text NOT NULL,
    approved_by text,
    approved_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    error text,
    version integer,
    previous_scripts jsonb,
    template_name text,
    template_version integer,
    budget_usd numeric,
    planner_cost_usd numeric DEFAULT 0 NOT NULL,
    source_ask_id text,
    source_exploration_id uuid
);

--
-- Name: research_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.research_sessions (
    session_id character varying NOT NULL,
    project_id character varying NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: review_cosigns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_cosigns (
    id bigint NOT NULL,
    run_id text NOT NULL,
    review_item_id bigint,
    "row" jsonb NOT NULL,
    reviewer text,
    user_id text,
    role text,
    decided_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: review_cosigns_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.review_cosigns ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.review_cosigns_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: review_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_decisions (
    id bigint NOT NULL,
    run_id text NOT NULL,
    review_item_id bigint,
    decision public.decision_kind,
    "row" jsonb NOT NULL,
    reviewer text,
    user_id text,
    role text,
    edited_value jsonb,
    comment text,
    decided_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: review_decisions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.review_decisions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.review_decisions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: review_item_observations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_item_observations (
    review_item_id bigint NOT NULL,
    observation_id bigint NOT NULL
);

--
-- Name: review_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_items (
    id bigint NOT NULL,
    run_id text NOT NULL,
    company_id uuid,
    item_key text NOT NULL,
    observation_id bigint,
    payload jsonb NOT NULL,
    state public.item_state NOT NULL,
    queued_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: review_items_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.review_items ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.review_items_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: rfp_library_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rfp_library_entries (
    id bigint NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    tags jsonb DEFAULT '[]'::jsonb NOT NULL,
    source_file text,
    source_location text,
    source_project_id bigint,
    written_by text,
    approved_on date NOT NULL,
    review_by date NOT NULL,
    owner text,
    has_figures boolean NOT NULL,
    status text DEFAULT 'active'::text NOT NULL
);

--
-- Name: rfp_library_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rfp_library_entries ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.rfp_library_entries_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: rfp_projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rfp_projects (
    id bigint NOT NULL,
    investor text NOT NULL,
    due_date date,
    filename text NOT NULL,
    content_key text NOT NULL,
    run_id text,
    run_status text NOT NULL,
    not_located integer DEFAULT 0 NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: rfp_projects_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rfp_projects ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.rfp_projects_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: rfp_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rfp_questions (
    id bigint NOT NULL,
    project_id bigint NOT NULL,
    "position" integer NOT NULL,
    location text NOT NULL,
    answer_location text NOT NULL,
    question text NOT NULL,
    answer text DEFAULT ''::text NOT NULL,
    status text NOT NULL,
    flags jsonb DEFAULT '[]'::jsonb NOT NULL,
    sources jsonb DEFAULT '[]'::jsonb NOT NULL,
    assignee text,
    last_editor text,
    base_entry_id bigint,
    document_priority integer
);

--
-- Name: rfp_questions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rfp_questions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.rfp_questions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: rfp_reference_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rfp_reference_documents (
    id bigint NOT NULL,
    title text NOT NULL,
    filename text NOT NULL,
    content_key text NOT NULL,
    full_text text NOT NULL,
    page_breaks jsonb DEFAULT '[]'::jsonb NOT NULL,
    document_date date NOT NULL,
    review_by date NOT NULL,
    priority integer DEFAULT 1 NOT NULL,
    status text DEFAULT 'active'::text NOT NULL,
    uploaded_by text NOT NULL
);

--
-- Name: rfp_reference_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rfp_reference_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.rfp_reference_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: run_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.run_companies (
    run_id text NOT NULL,
    company_id uuid NOT NULL,
    ordinal integer NOT NULL,
    ref jsonb NOT NULL
);

--
-- Name: run_errors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.run_errors (
    id bigint NOT NULL,
    run_id text NOT NULL,
    company_id uuid,
    error jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: run_errors_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.run_errors ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.run_errors_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: run_held_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.run_held_documents (
    run_id text NOT NULL,
    company_id uuid NOT NULL,
    doc_id text NOT NULL,
    reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: run_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.run_results (
    id bigint NOT NULL,
    run_id text NOT NULL,
    result_key text NOT NULL,
    company_id uuid,
    result jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: run_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.run_results ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.run_results_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.runs (
    run_id text NOT NULL,
    run_type text NOT NULL,
    status public.run_status NOT NULL,
    params jsonb,
    company_count integer DEFAULT 0 NOT NULL,
    completed_count integer DEFAULT 0 NOT NULL,
    failed_count integer DEFAULT 0 NOT NULL,
    review_count integer DEFAULT 0 NOT NULL,
    input_tokens bigint DEFAULT '0'::bigint NOT NULL,
    output_tokens bigint DEFAULT '0'::bigint NOT NULL,
    cache_read_tokens bigint DEFAULT '0'::bigint NOT NULL,
    cache_creation_tokens bigint DEFAULT '0'::bigint NOT NULL,
    estimated_cost_usd numeric,
    batch_saved_usd numeric,
    batch_wait jsonb,
    model text,
    verifier_model text,
    error text,
    cancel_requested boolean DEFAULT false NOT NULL,
    companies_saved_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: sandbox_execution_calls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sandbox_execution_calls (
    id bigint NOT NULL,
    token_sha256 text NOT NULL,
    capability_id text NOT NULL,
    args jsonb,
    result_bytes integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: sandbox_execution_calls_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sandbox_execution_calls_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: sandbox_execution_calls_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sandbox_execution_calls_id_seq OWNED BY public.sandbox_execution_calls.id;

--
-- Name: sandbox_executions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sandbox_executions (
    token_sha256 text NOT NULL,
    principal_json jsonb NOT NULL,
    capabilities text[] NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    call_count integer DEFAULT 0 NOT NULL,
    breach text,
    released_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    exploration_id uuid,
    call_limit integer
);

--
-- Name: scorecards; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.scorecards (
    scorecard_id character varying NOT NULL,
    version integer NOT NULL,
    project_id character varying NOT NULL,
    name text NOT NULL,
    status character varying NOT NULL,
    indicator_rules_jsonb jsonb NOT NULL,
    groups_jsonb jsonb NOT NULL,
    conditional_functions_jsonb jsonb NOT NULL,
    rating_scale_jsonb jsonb NOT NULL,
    created_by character varying,
    ratified_by character varying,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: section_hits; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.section_hits (
    hit_id bigint NOT NULL,
    field_id character varying NOT NULL,
    doc_type character varying NOT NULL,
    role text NOT NULL,
    doc_id character varying NOT NULL,
    section_id character varying NOT NULL,
    observation_id integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: section_hits_hit_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.section_hits_hit_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: section_hits_hit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.section_hits_hit_id_seq OWNED BY public.section_hits.hit_id;

--
-- Name: securities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.securities (
    security_id character varying NOT NULL,
    isin character varying,
    name character varying NOT NULL,
    asset_class character varying NOT NULL,
    currency character varying NOT NULL,
    company_id character varying,
    company_uuid uuid
);

--
-- Name: security_resolutions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.security_resolutions (
    security_id character varying NOT NULL,
    company_id character varying,
    confidence double precision NOT NULL,
    method character varying NOT NULL,
    needs_review boolean NOT NULL,
    resolved_at character varying NOT NULL,
    company_uuid uuid
);

--
-- Name: semantic_metric_overlays; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.semantic_metric_overlays (
    field_id text NOT NULL,
    aggregation_policy text,
    numerator_field_id text,
    denominator_field_id text,
    synonyms text[] DEFAULT '{}'::text[] NOT NULL,
    domain text,
    description_override text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_semantic_metric_overlays_policy CHECK (((aggregation_policy IS NULL) OR (aggregation_policy = ANY (ARRAY['sum'::text, 'mv_weighted_avg'::text, 'evic_weighted'::text, 'ratio_of_sums'::text, 'latest'::text, 'count'::text, 'count_distinct'::text, 'non_additive'::text]))))
);

--
-- Name: signal_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signal_items (
    content_hash character varying NOT NULL,
    source character varying NOT NULL,
    source_type character varying NOT NULL,
    title text NOT NULL,
    text text NOT NULL,
    url text NOT NULL,
    raw_entity_names jsonb NOT NULL,
    published_at timestamp with time zone,
    published_at_is_estimated boolean NOT NULL,
    item_at timestamp with time zone NOT NULL,
    first_seen_at timestamp with time zone NOT NULL,
    last_seen_at timestamp with time zone NOT NULL
);

--
-- Name: signal_scans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signal_scans (
    scan_id character varying NOT NULL,
    kind character varying NOT NULL,
    run_id character varying,
    started_at timestamp with time zone NOT NULL,
    finished_at timestamp with time zone NOT NULL,
    items_fetched jsonb NOT NULL,
    items_new jsonb NOT NULL,
    fetch_failures jsonb DEFAULT '{}'::jsonb,
    lag_hours jsonb DEFAULT '{}'::jsonb,
    unclustered_share double precision
);

--
-- Name: source_loads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.source_loads (
    load_id bigint NOT NULL,
    source_id bigint NOT NULL,
    fetched_at timestamp with time zone DEFAULT now() NOT NULL,
    as_of date,
    request jsonb,
    payload_uri text,
    payload_sha text NOT NULL,
    status public.load_status NOT NULL,
    error text
);

--
-- Name: source_loads_load_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.source_loads ALTER COLUMN load_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.source_loads_load_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: stw_activities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_activities (
    activity_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    engagement_id text NOT NULL,
    objective_id text,
    occurred_at timestamp with time zone,
    type text DEFAULT 'other'::text NOT NULL,
    activity_type text,
    interaction_type text,
    is_initiation boolean DEFAULT false NOT NULL,
    summary text,
    doc_ref text,
    logged_by text
);

--
-- Name: stw_commitments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_commitments (
    commitment_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    engagement_id text NOT NULL,
    objective_id text,
    text text NOT NULL,
    made_at timestamp with time zone,
    target_date text,
    recorded_by text,
    status text DEFAULT 'open'::text NOT NULL,
    validated_by text,
    validated_at timestamp with time zone,
    evidence text,
    proof_statement text
);

--
-- Name: stw_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_companies (
    company_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    name text,
    sector text,
    created_at timestamp with time zone,
    updated_at timestamp with time zone
);

--
-- Name: stw_contacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_contacts (
    contact_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    company_id text NOT NULL,
    name text NOT NULL,
    role text,
    email text,
    phone text,
    last_contacted_at timestamp with time zone
);

--
-- Name: stw_engagements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_engagements (
    engagement_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    company_id text NOT NULL,
    theme text,
    fir_theme text,
    esg_pillars text[] DEFAULT '{}'::text[] NOT NULL,
    rationale text,
    engager_role text,
    started_at timestamp with time zone,
    status text,
    severity text,
    trigger_source text,
    source_detail text,
    milestone_stage text,
    escalation_stage text,
    tags text[] DEFAULT '{}'::text[] NOT NULL,
    planned_meeting_date date
);

--
-- Name: stw_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_events (
    event_id bigint NOT NULL,
    source text NOT NULL,
    external_id text,
    company_id text,
    event_type text NOT NULL,
    detail jsonb,
    at timestamp with time zone
);

--
-- Name: stw_events_event_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.stw_events_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: stw_events_event_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.stw_events_event_id_seq OWNED BY public.stw_events.event_id;

--
-- Name: stw_evidence_suggestions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_evidence_suggestions (
    suggestion_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    kind text NOT NULL,
    company_id text NOT NULL,
    engagement_id text NOT NULL,
    item_kind text,
    item_id text,
    activity_id text,
    verdict text,
    text text,
    proof_statement text,
    target_date text,
    doc_id text,
    doc_type text,
    doc_title text,
    quote text NOT NULL,
    page integer,
    reason text,
    status text DEFAULT 'pending'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    decided_by text,
    decided_at timestamp with time zone,
    reject_reason text,
    created_commitment_id text
);

--
-- Name: stw_objectives; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_objectives (
    objective_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    engagement_id text NOT NULL,
    description text,
    objective_type text,
    status text,
    result text,
    receptiveness text,
    escalated boolean DEFAULT false NOT NULL,
    follows_objective_id text,
    started_at timestamp with time zone,
    target_date text,
    closed_at timestamp with time zone,
    outcome text,
    influence_level text,
    influence_evidence text,
    evidence_url text,
    proof_statement text
);

--
-- Name: stw_transitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_transitions (
    transition_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    engagement_id text NOT NULL,
    kind text NOT NULL,
    stage text,
    changed_at timestamp with time zone,
    decided_by text,
    reason text
);

--
-- Name: stw_watch_topics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stw_watch_topics (
    topic_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    engagement_id text NOT NULL,
    question text NOT NULL,
    proof_statement text,
    target_date text,
    status text DEFAULT 'open'::text NOT NULL,
    created_by text,
    created_at timestamp with time zone DEFAULT now(),
    closed_by text,
    closed_at timestamp with time zone
);

--
-- Name: theme_graph_edges; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.theme_graph_edges (
    taxonomy_id character varying NOT NULL,
    taxonomy_version integer NOT NULL,
    edge_id character varying NOT NULL,
    relation character varying NOT NULL,
    from_node_id character varying NOT NULL,
    to_node_id character varying NOT NULL,
    specificity character varying,
    dependency character varying,
    substitutability character varying,
    geography jsonb NOT NULL,
    sources jsonb NOT NULL,
    status character varying NOT NULL,
    proposer jsonb NOT NULL,
    proposed_at timestamp with time zone NOT NULL,
    reviewed_by character varying,
    reviewed_at timestamp with time zone,
    review_reason text,
    methodology_version character varying(40) NOT NULL,
    effective_from date,
    effective_to date,
    CONSTRAINT ck_theme_graph_edges_status CHECK ((status IN ('proposed', 'approved', 'rejected')))
);

--
-- Name: theme_graph_nodes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.theme_graph_nodes (
    taxonomy_id character varying NOT NULL,
    taxonomy_version integer NOT NULL,
    node_id character varying NOT NULL,
    kind character varying NOT NULL,
    name text NOT NULL,
    definition text NOT NULL,
    synonyms jsonb NOT NULL,
    abbreviations jsonb NOT NULL,
    translations jsonb NOT NULL,
    industry_codes jsonb NOT NULL,
    external_ids jsonb NOT NULL,
    activity_id character varying,
    sources jsonb NOT NULL,
    status character varying NOT NULL,
    proposer jsonb NOT NULL,
    proposed_at timestamp with time zone NOT NULL,
    reviewed_by character varying,
    reviewed_at timestamp with time zone,
    review_reason text,
    methodology_version character varying(40) NOT NULL,
    effective_from date,
    effective_to date,
    CONSTRAINT ck_theme_graph_nodes_kind CHECK ((kind IN ('Theme', 'SubTheme', 'BusinessActivity', 'ProductTechnology', 'InputMaterial', 'Application'))),
    CONSTRAINT ck_theme_graph_nodes_status CHECK ((status IN ('proposed', 'approved', 'rejected')))
);

--
-- Name: theme_graphs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.theme_graphs (
    taxonomy_id character varying NOT NULL,
    taxonomy_version integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying NOT NULL,
    copied_from_version integer
);

--
-- Name: theme_knowledge_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.theme_knowledge_entries (
    taxonomy_id character varying NOT NULL,
    taxonomy_version integer NOT NULL,
    entry_id character varying NOT NULL,
    kind character varying NOT NULL,
    node_id character varying,
    body jsonb NOT NULL,
    sources jsonb NOT NULL,
    status character varying NOT NULL,
    proposer jsonb NOT NULL,
    proposed_at timestamp with time zone NOT NULL,
    reviewed_by character varying,
    reviewed_at timestamp with time zone,
    review_reason text,
    methodology_version character varying(40) NOT NULL,
    effective_from date,
    effective_to date,
    CONSTRAINT ck_theme_knowledge_entries_kind CHECK ((kind IN ('boundary_case', 'metric_pattern', 'reference_company'))),
    CONSTRAINT ck_theme_knowledge_entries_status CHECK ((status IN ('proposed', 'approved', 'rejected')))
);

--
-- Name: value_chain_link_rules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.value_chain_link_rules (
    subject character varying NOT NULL,
    kind character varying NOT NULL,
    parts jsonb NOT NULL,
    set_by character varying NOT NULL,
    set_at character varying NOT NULL
);

--
-- Name: value_citations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.value_citations (
    id bigint NOT NULL,
    observation_id bigint NOT NULL,
    doc_id text NOT NULL,
    content_key text,
    page integer,
    sheet text,
    location text,
    quote text,
    span_text text,
    char_start integer,
    char_end integer,
    table_ref jsonb,
    passage_id text,
    grounded boolean DEFAULT false NOT NULL,
    match_method text,
    match_score double precision,
    role public.citation_role NOT NULL
);

--
-- Name: value_citations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.value_citations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.value_citations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: vote_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vote_decisions (
    decision_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    item_id text NOT NULL,
    vote text NOT NULL,
    vote_label text,
    against_management boolean,
    shares_voted double precision,
    rationale text,
    decided_by text,
    decided_at timestamp with time zone,
    run_id text
);

--
-- Name: vote_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vote_items (
    item_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    meeting_id text NOT NULL,
    item_number text,
    description text,
    categories text[] DEFAULT '{}'::text[] NOT NULL,
    proponent text,
    management_recommendation text
);

--
-- Name: vote_meetings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vote_meetings (
    meeting_id text NOT NULL,
    source text NOT NULL,
    external_id text,
    company_id text,
    issuer_name text,
    isin text,
    cusip text,
    meeting_date timestamp with time zone,
    meeting_type text
);

--
-- Name: fact_events event_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_events ALTER COLUMN event_id SET DEFAULT nextval('public.fact_events_event_id_seq'::regclass);

--
-- Name: holdings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holdings ALTER COLUMN id SET DEFAULT nextval('public.holdings_id_seq'::regclass);

--
-- Name: sandbox_execution_calls id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sandbox_execution_calls ALTER COLUMN id SET DEFAULT nextval('public.sandbox_execution_calls_id_seq'::regclass);

--
-- Name: section_hits hit_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_hits ALTER COLUMN hit_id SET DEFAULT nextval('public.section_hits_hit_id_seq'::regclass);

--
-- Name: stw_events event_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_events ALTER COLUMN event_id SET DEFAULT nextval('public.stw_events_event_id_seq'::regclass);

--
-- Name: agent_artifacts agent_artifacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_artifacts
    ADD CONSTRAINT agent_artifacts_pkey PRIMARY KEY (artifact_id);

--
-- Name: agent_asks agent_asks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_asks
    ADD CONSTRAINT agent_asks_pkey PRIMARY KEY (id);

--
-- Name: agent_board_blocks agent_board_blocks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_board_blocks
    ADD CONSTRAINT agent_board_blocks_pkey PRIMARY KEY (id);

--
-- Name: agent_board_versions agent_board_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_board_versions
    ADD CONSTRAINT agent_board_versions_pkey PRIMARY KEY (block_id, version);

--
-- Name: agent_explorations agent_explorations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_explorations
    ADD CONSTRAINT agent_explorations_pkey PRIMARY KEY (id);

--
-- Name: app_documents app_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_documents
    ADD CONSTRAINT app_documents_pkey PRIMARY KEY (namespace, doc_key);

--
-- Name: assessment_handoffs assessment_handoffs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_handoffs
    ADD CONSTRAINT assessment_handoffs_pkey PRIMARY KEY (handoff_id);

--
-- Name: assessment_issuer_scores assessment_issuer_scores_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_issuer_scores
    ADD CONSTRAINT assessment_issuer_scores_pkey PRIMARY KEY (assessment_id, issuer_ref);

--
-- Name: assessment_projects assessment_projects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_projects
    ADD CONSTRAINT assessment_projects_pkey PRIMARY KEY (project_id);

--
-- Name: assessment_snapshots assessment_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_snapshots
    ADD CONSTRAINT assessment_snapshots_pkey PRIMARY KEY (assessment_id);

--
-- Name: backbone_codes backbone_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.backbone_codes
    ADD CONSTRAINT backbone_codes_pkey PRIMARY KEY (scheme, code);

--
-- Name: backbone_links backbone_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.backbone_links
    ADD CONSTRAINT backbone_links_pkey PRIMARY KEY (from_scheme, from_code, to_scheme, to_code);

--
-- Name: barrier_cell_assessments barrier_cell_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_cell_assessments
    ADD CONSTRAINT barrier_cell_assessments_pkey PRIMARY KEY (project_id, code, region);

--
-- Name: barrier_choices barrier_choices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_choices
    ADD CONSTRAINT barrier_choices_pkey PRIMARY KEY (id);

--
-- Name: barrier_documents barrier_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_documents
    ADD CONSTRAINT barrier_documents_pkey PRIMARY KEY (id);

--
-- Name: barrier_extractions barrier_extractions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_extractions
    ADD CONSTRAINT barrier_extractions_pkey PRIMARY KEY (id);

--
-- Name: barrier_facts barrier_facts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_facts
    ADD CONSTRAINT barrier_facts_pkey PRIMARY KEY (id);

--
-- Name: barrier_source_documents barrier_source_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_source_documents
    ADD CONSTRAINT barrier_source_documents_pkey PRIMARY KEY (id);

--
-- Name: bom_lines bom_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bom_lines
    ADD CONSTRAINT bom_lines_pkey PRIMARY KEY (line_id);

--
-- Name: boms boms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.boms
    ADD CONSTRAINT boms_pkey PRIMARY KEY (bom_id);

--
-- Name: chunk_embeddings chunk_embeddings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chunk_embeddings
    ADD CONSTRAINT chunk_embeddings_pkey PRIMARY KEY (chunk_id, embed_model);

--
-- Name: companies companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (id);

--
-- Name: company_classifications company_classifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_classifications
    ADD CONSTRAINT company_classifications_pkey PRIMARY KEY (id);

--
-- Name: company_facts company_facts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_pkey PRIMARY KEY (id);

--
-- Name: company_identifiers company_identifiers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_identifiers
    ADD CONSTRAINT company_identifiers_pkey PRIMARY KEY (id);

--
-- Name: company_inputs company_inputs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_inputs
    ADD CONSTRAINT company_inputs_pkey PRIMARY KEY (project_id, issuer_ref);

--
-- Name: company_relations company_relations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_relations
    ADD CONSTRAINT company_relations_pkey PRIMARY KEY (id);

--
-- Name: custom_argus_presets custom_argus_presets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_argus_presets
    ADD CONSTRAINT custom_argus_presets_pkey PRIMARY KEY (schema_id);

--
-- Name: data_schema_fields data_schema_fields_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_schema_fields
    ADD CONSTRAINT data_schema_fields_pkey PRIMARY KEY (id);

--
-- Name: data_schemas data_schemas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_schemas
    ADD CONSTRAINT data_schemas_pkey PRIMARY KEY (schema_id, version);

--
-- Name: data_sources data_sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_sources
    ADD CONSTRAINT data_sources_pkey PRIMARY KEY (source_id);

--
-- Name: data_sources data_sources_slug_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_sources
    ADD CONSTRAINT data_sources_slug_key UNIQUE (slug);

--
-- Name: desk_chats desk_chats_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_chats
    ADD CONSTRAINT desk_chats_pkey PRIMARY KEY (id);

--
-- Name: desk_scope desk_scope_chat_id_kind_ref_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_scope
    ADD CONSTRAINT desk_scope_chat_id_kind_ref_key UNIQUE (chat_id, kind, ref);

--
-- Name: desk_scope desk_scope_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_scope
    ADD CONSTRAINT desk_scope_pkey PRIMARY KEY (id);

--
-- Name: desk_turns desk_turns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_turns
    ADD CONSTRAINT desk_turns_pkey PRIMARY KEY (id);

--
-- Name: desk_uploads desk_uploads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_uploads
    ADD CONSTRAINT desk_uploads_pkey PRIMARY KEY (id);

--
-- Name: document_chunks document_chunks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT document_chunks_pkey PRIMARY KEY (chunk_id);

--
-- Name: document_sections document_sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_sections
    ADD CONSTRAINT document_sections_pkey PRIMARY KEY (section_id);

--
-- Name: documents documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (doc_id);

--
-- Name: fact_events fact_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_events
    ADD CONSTRAINT fact_events_pkey PRIMARY KEY (event_id);

--
-- Name: field_definitions field_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_definitions
    ADD CONSTRAINT field_definitions_pkey PRIMARY KEY (field_id, version);

--
-- Name: field_observations field_observations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_pkey PRIMARY KEY (id);

--
-- Name: fields fields_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fields
    ADD CONSTRAINT fields_pkey PRIMARY KEY (field_id);

--
-- Name: holdings holdings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holdings
    ADD CONSTRAINT holdings_pkey PRIMARY KEY (id);

--
-- Name: legacy_companies legacy_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.legacy_companies
    ADD CONSTRAINT legacy_companies_pkey PRIMARY KEY (company_id);

--
-- Name: portfolios portfolios_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.portfolios
    ADD CONSTRAINT portfolios_pkey PRIMARY KEY (portfolio_id);

--
-- Name: project_barrier_criteria project_barrier_criteria_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_barrier_criteria
    ADD CONSTRAINT project_barrier_criteria_pkey PRIMARY KEY (project_id, code);

--
-- Name: project_benchmarks project_benchmarks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_benchmarks
    ADD CONSTRAINT project_benchmarks_pkey PRIMARY KEY (project_id, sector);

--
-- Name: project_indicators project_indicators_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_indicators
    ADD CONSTRAINT project_indicators_pkey PRIMARY KEY (project_id, indicator_id);

--
-- Name: provider_metric_codes provider_metric_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.provider_metric_codes
    ADD CONSTRAINT provider_metric_codes_pkey PRIMARY KEY (id);

--
-- Name: published_facts published_facts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.published_facts
    ADD CONSTRAINT published_facts_pkey PRIMARY KEY (fact_id);

--
-- Name: refine_turns refine_turns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refine_turns
    ADD CONSTRAINT refine_turns_pkey PRIMARY KEY (id);

--
-- Name: releases releases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.releases
    ADD CONSTRAINT releases_pkey PRIMARY KEY (release_id);

--
-- Name: research_plan_calls research_plan_calls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plan_calls
    ADD CONSTRAINT research_plan_calls_pkey PRIMARY KEY (plan_id, seq);

--
-- Name: research_plan_templates research_plan_templates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plan_templates
    ADD CONSTRAINT research_plan_templates_pkey PRIMARY KEY (name, version);

--
-- Name: research_plans research_plans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plans
    ADD CONSTRAINT research_plans_pkey PRIMARY KEY (id);

--
-- Name: research_sessions research_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_sessions
    ADD CONSTRAINT research_sessions_pkey PRIMARY KEY (session_id);

--
-- Name: review_cosigns review_cosigns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_cosigns
    ADD CONSTRAINT review_cosigns_pkey PRIMARY KEY (id);

--
-- Name: review_decisions review_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_pkey PRIMARY KEY (id);

--
-- Name: review_item_observations review_item_observations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_item_observations
    ADD CONSTRAINT review_item_observations_pkey PRIMARY KEY (review_item_id, observation_id);

--
-- Name: review_items review_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_items
    ADD CONSTRAINT review_items_pkey PRIMARY KEY (id);

--
-- Name: rfp_library_entries rfp_library_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_library_entries
    ADD CONSTRAINT rfp_library_entries_pkey PRIMARY KEY (id);

--
-- Name: rfp_projects rfp_projects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_projects
    ADD CONSTRAINT rfp_projects_pkey PRIMARY KEY (id);

--
-- Name: rfp_questions rfp_questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_questions
    ADD CONSTRAINT rfp_questions_pkey PRIMARY KEY (id);

--
-- Name: rfp_reference_documents rfp_reference_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_reference_documents
    ADD CONSTRAINT rfp_reference_documents_pkey PRIMARY KEY (id);

--
-- Name: run_companies run_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_companies
    ADD CONSTRAINT run_companies_pkey PRIMARY KEY (run_id, company_id);

--
-- Name: run_errors run_errors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_errors
    ADD CONSTRAINT run_errors_pkey PRIMARY KEY (id);

--
-- Name: run_held_documents run_held_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_held_documents
    ADD CONSTRAINT run_held_documents_pkey PRIMARY KEY (run_id, company_id, doc_id);

--
-- Name: run_results run_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_results
    ADD CONSTRAINT run_results_pkey PRIMARY KEY (id);

--
-- Name: runs runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.runs
    ADD CONSTRAINT runs_pkey PRIMARY KEY (run_id);

--
-- Name: sandbox_execution_calls sandbox_execution_calls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sandbox_execution_calls
    ADD CONSTRAINT sandbox_execution_calls_pkey PRIMARY KEY (id);

--
-- Name: sandbox_executions sandbox_executions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sandbox_executions
    ADD CONSTRAINT sandbox_executions_pkey PRIMARY KEY (token_sha256);

--
-- Name: scorecards scorecards_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.scorecards
    ADD CONSTRAINT scorecards_pkey PRIMARY KEY (scorecard_id, version);

--
-- Name: section_hits section_hits_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_hits
    ADD CONSTRAINT section_hits_pkey PRIMARY KEY (hit_id);

--
-- Name: securities securities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.securities
    ADD CONSTRAINT securities_pkey PRIMARY KEY (security_id);

--
-- Name: security_resolutions security_resolutions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_resolutions
    ADD CONSTRAINT security_resolutions_pkey PRIMARY KEY (security_id);

--
-- Name: semantic_metric_overlays semantic_metric_overlays_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.semantic_metric_overlays
    ADD CONSTRAINT semantic_metric_overlays_pkey PRIMARY KEY (field_id);

--
-- Name: signal_items signal_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signal_items
    ADD CONSTRAINT signal_items_pkey PRIMARY KEY (content_hash);

--
-- Name: signal_scans signal_scans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signal_scans
    ADD CONSTRAINT signal_scans_pkey PRIMARY KEY (scan_id);

--
-- Name: source_loads source_loads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_loads
    ADD CONSTRAINT source_loads_pkey PRIMARY KEY (load_id);

--
-- Name: stw_activities stw_activities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_activities
    ADD CONSTRAINT stw_activities_pkey PRIMARY KEY (activity_id);

--
-- Name: stw_commitments stw_commitments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_commitments
    ADD CONSTRAINT stw_commitments_pkey PRIMARY KEY (commitment_id);

--
-- Name: stw_companies stw_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_companies
    ADD CONSTRAINT stw_companies_pkey PRIMARY KEY (company_id);

--
-- Name: stw_contacts stw_contacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_contacts
    ADD CONSTRAINT stw_contacts_pkey PRIMARY KEY (contact_id);

--
-- Name: stw_engagements stw_engagements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_engagements
    ADD CONSTRAINT stw_engagements_pkey PRIMARY KEY (engagement_id);

--
-- Name: stw_events stw_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_events
    ADD CONSTRAINT stw_events_pkey PRIMARY KEY (event_id);

--
-- Name: stw_evidence_suggestions stw_evidence_suggestions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_evidence_suggestions
    ADD CONSTRAINT stw_evidence_suggestions_pkey PRIMARY KEY (suggestion_id);

--
-- Name: stw_objectives stw_objectives_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_objectives
    ADD CONSTRAINT stw_objectives_pkey PRIMARY KEY (objective_id);

--
-- Name: stw_transitions stw_transitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_transitions
    ADD CONSTRAINT stw_transitions_pkey PRIMARY KEY (transition_id);

--
-- Name: stw_watch_topics stw_watch_topics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_watch_topics
    ADD CONSTRAINT stw_watch_topics_pkey PRIMARY KEY (topic_id);

--
-- Name: theme_graph_edges theme_graph_edges_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_edges
    ADD CONSTRAINT theme_graph_edges_pkey PRIMARY KEY (taxonomy_id, taxonomy_version, edge_id);

--
-- Name: theme_graph_nodes theme_graph_nodes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_nodes
    ADD CONSTRAINT theme_graph_nodes_pkey PRIMARY KEY (taxonomy_id, taxonomy_version, node_id);

--
-- Name: theme_graphs theme_graphs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graphs
    ADD CONSTRAINT theme_graphs_pkey PRIMARY KEY (taxonomy_id, taxonomy_version);

--
-- Name: theme_knowledge_entries theme_knowledge_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_knowledge_entries
    ADD CONSTRAINT theme_knowledge_entries_pkey PRIMARY KEY (taxonomy_id, taxonomy_version, entry_id);

--
-- Name: barrier_extractions uq_barrier_extractions_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_extractions
    ADD CONSTRAINT uq_barrier_extractions_key UNIQUE (code, region, fact, source_document_id, fingerprint);

--
-- Name: bom_lines uq_bom_lines_position; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bom_lines
    ADD CONSTRAINT uq_bom_lines_position UNIQUE (bom_id, "position");

--
-- Name: boms uq_boms_node; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.boms
    ADD CONSTRAINT uq_boms_node UNIQUE (taxonomy_id, taxonomy_version, node_id);

--
-- Name: company_relations uq_company_relations_version; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_relations
    ADD CONSTRAINT uq_company_relations_version UNIQUE (subject_id, object_id, kind, effective_date, published_at);

--
-- Name: data_schema_fields uq_data_schema_fields; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_schema_fields
    ADD CONSTRAINT uq_data_schema_fields UNIQUE (schema_id, schema_version, field_id);

--
-- Name: document_sections uq_document_sections_ordinal; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_sections
    ADD CONSTRAINT uq_document_sections_ordinal UNIQUE (content_key, parser_version, ordinal);

--
-- Name: holdings uq_holdings_kind_holder_security_date; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holdings
    ADD CONSTRAINT uq_holdings_kind_holder_security_date UNIQUE (kind, portfolio_id, security_id, as_of_date);

--
-- Name: provider_metric_codes uq_provider_metric_codes; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.provider_metric_codes
    ADD CONSTRAINT uq_provider_metric_codes UNIQUE (source_id, provider_code);

--
-- Name: published_facts uq_published_facts_key_version; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.published_facts
    ADD CONSTRAINT uq_published_facts_key_version UNIQUE (issuer_key, field_id, period_end, basis, version);

--
-- Name: review_items uq_review_items_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_items
    ADD CONSTRAINT uq_review_items_key UNIQUE (run_id, item_key);

--
-- Name: rfp_questions uq_rfp_questions_location; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_questions
    ADD CONSTRAINT uq_rfp_questions_location UNIQUE (project_id, location);

--
-- Name: run_results uq_run_results_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_results
    ADD CONSTRAINT uq_run_results_key UNIQUE (run_id, result_key);

--
-- Name: source_loads uq_source_loads_payload; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_loads
    ADD CONSTRAINT uq_source_loads_payload UNIQUE (source_id, payload_sha);

--
-- Name: stw_activities uq_stw_activities_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_activities
    ADD CONSTRAINT uq_stw_activities_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_commitments uq_stw_commitments_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_commitments
    ADD CONSTRAINT uq_stw_commitments_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_companies uq_stw_companies_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_companies
    ADD CONSTRAINT uq_stw_companies_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_contacts uq_stw_contacts_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_contacts
    ADD CONSTRAINT uq_stw_contacts_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_engagements uq_stw_engagements_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_engagements
    ADD CONSTRAINT uq_stw_engagements_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_events uq_stw_events_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_events
    ADD CONSTRAINT uq_stw_events_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_evidence_suggestions uq_stw_evidence_suggestions_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_evidence_suggestions
    ADD CONSTRAINT uq_stw_evidence_suggestions_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_objectives uq_stw_objectives_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_objectives
    ADD CONSTRAINT uq_stw_objectives_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_transitions uq_stw_transitions_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_transitions
    ADD CONSTRAINT uq_stw_transitions_source_external_id UNIQUE (source, external_id);

--
-- Name: stw_watch_topics uq_stw_watch_topics_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_watch_topics
    ADD CONSTRAINT uq_stw_watch_topics_source_external_id UNIQUE (source, external_id);

--
-- Name: theme_graph_edges uq_theme_graph_edges_triple; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_edges
    ADD CONSTRAINT uq_theme_graph_edges_triple UNIQUE (taxonomy_id, taxonomy_version, relation, from_node_id, to_node_id);

--
-- Name: vote_decisions uq_vote_decisions_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_decisions
    ADD CONSTRAINT uq_vote_decisions_source_external_id UNIQUE (source, external_id);

--
-- Name: vote_items uq_vote_items_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_items
    ADD CONSTRAINT uq_vote_items_source_external_id UNIQUE (source, external_id);

--
-- Name: vote_meetings uq_vote_meetings_source_external_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_meetings
    ADD CONSTRAINT uq_vote_meetings_source_external_id UNIQUE (source, external_id);

--
-- Name: value_chain_link_rules value_chain_link_rules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.value_chain_link_rules
    ADD CONSTRAINT value_chain_link_rules_pkey PRIMARY KEY (subject);

--
-- Name: value_citations value_citations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.value_citations
    ADD CONSTRAINT value_citations_pkey PRIMARY KEY (id);

--
-- Name: vote_decisions vote_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_decisions
    ADD CONSTRAINT vote_decisions_pkey PRIMARY KEY (decision_id);

--
-- Name: vote_items vote_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_items
    ADD CONSTRAINT vote_items_pkey PRIMARY KEY (item_id);

--
-- Name: vote_meetings vote_meetings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_meetings
    ADD CONSTRAINT vote_meetings_pkey PRIMARY KEY (meeting_id);

--
-- Name: ix_agent_artifacts_exploration_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_artifacts_exploration_id ON public.agent_artifacts USING btree (exploration_id);

--
-- Name: ix_agent_board_blocks_board; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_board_blocks_board ON public.agent_board_blocks USING btree (thread_kind, thread_id, "position");

--
-- Name: ix_assessment_handoffs_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_handoffs_project_id ON public.assessment_handoffs USING btree (project_id);

--
-- Name: ix_assessment_issuer_scores_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_issuer_scores_project_id ON public.assessment_issuer_scores USING btree (project_id);

--
-- Name: ix_assessment_snapshots_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assessment_snapshots_project_id ON public.assessment_snapshots USING btree (project_id);

--
-- Name: ix_barrier_choices_cell; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_barrier_choices_cell ON public.barrier_choices USING btree (code, region);

--
-- Name: ix_barrier_facts_cell; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_barrier_facts_cell ON public.barrier_facts USING btree (code, region);

--
-- Name: ix_barrier_source_documents_key; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_barrier_source_documents_key ON public.barrier_source_documents USING btree (source_key, id);

--
-- Name: ix_company_identifiers_company; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_company_identifiers_company ON public.company_identifiers USING btree (company_id);

--
-- Name: ix_custom_argus_presets_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_custom_argus_presets_project_id ON public.custom_argus_presets USING btree (project_id);

--
-- Name: ix_desk_uploads_chat_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_desk_uploads_chat_id ON public.desk_uploads USING btree (chat_id);

--
-- Name: ix_desk_uploads_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_desk_uploads_created_at ON public.desk_uploads USING btree (created_at);

--
-- Name: ix_document_chunks_company; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_chunks_company ON public.document_chunks USING btree (company_id);

--
-- Name: ix_document_chunks_doc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_chunks_doc ON public.document_chunks USING btree (doc_id, parser_version, chunker_version);

--
-- Name: ix_document_chunks_section; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_chunks_section ON public.document_chunks USING btree (section_id);

--
-- Name: ix_document_chunks_tsv; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_chunks_tsv ON public.document_chunks USING gin (tsv);

--
-- Name: ix_documents_company_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_company_type ON public.documents USING btree (company_id, doc_type);

--
-- Name: ix_documents_content; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_content ON public.documents USING btree (content_key);

--
-- Name: ix_fact_events_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fact_events_at ON public.fact_events USING btree (at);

--
-- Name: ix_field_observations_key; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_field_observations_key ON public.field_observations USING btree (company_id, field_id, period_end);

--
-- Name: ix_holdings_as_of_date_portfolio; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_holdings_as_of_date_portfolio ON public.holdings USING btree (as_of_date, portfolio_id);

--
-- Name: ix_published_facts_company_key; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_published_facts_company_key ON public.published_facts USING btree (company_id, field_id, period_end, basis);

--
-- Name: ix_published_facts_current; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_published_facts_current ON public.published_facts USING btree (issuer_key, field_id, period_end, basis, valid_to);

--
-- Name: ix_published_facts_valid_from; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_published_facts_valid_from ON public.published_facts USING btree (valid_from);

--
-- Name: ix_releases_doc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_releases_doc ON public.releases USING btree (doc_id);

--
-- Name: ix_releases_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_releases_run ON public.releases USING btree (run_id);

--
-- Name: ix_research_sessions_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_research_sessions_project_id ON public.research_sessions USING btree (project_id);

--
-- Name: ix_rfp_questions_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rfp_questions_project_id ON public.rfp_questions USING btree (project_id);

--
-- Name: ix_sandbox_execution_calls_token_sha256; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sandbox_execution_calls_token_sha256 ON public.sandbox_execution_calls USING btree (token_sha256);

--
-- Name: ix_sandbox_executions_expires_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sandbox_executions_expires_at ON public.sandbox_executions USING btree (expires_at);

--
-- Name: ix_sandbox_executions_exploration_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sandbox_executions_exploration_id ON public.sandbox_executions USING btree (exploration_id);

--
-- Name: ix_scorecards_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_scorecards_project_id ON public.scorecards USING btree (project_id);

--
-- Name: ix_section_hits_field; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_section_hits_field ON public.section_hits USING btree (field_id, doc_type, role);

--
-- Name: ix_signal_items_item_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_signal_items_item_at ON public.signal_items USING btree (item_at);

--
-- Name: ix_signal_scans_finished_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_signal_scans_finished_at ON public.signal_scans USING btree (finished_at);

--
-- Name: ix_stw_activities_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_activities_engagement_id ON public.stw_activities USING btree (engagement_id);

--
-- Name: ix_stw_activities_objective_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_activities_objective_id ON public.stw_activities USING btree (objective_id);

--
-- Name: ix_stw_commitments_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_commitments_engagement_id ON public.stw_commitments USING btree (engagement_id);

--
-- Name: ix_stw_contacts_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_contacts_company_id ON public.stw_contacts USING btree (company_id);

--
-- Name: ix_stw_engagements_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_engagements_company_id ON public.stw_engagements USING btree (company_id);

--
-- Name: ix_stw_events_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_events_company_id ON public.stw_events USING btree (company_id);

--
-- Name: ix_stw_evidence_suggestions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_evidence_suggestions_company_id ON public.stw_evidence_suggestions USING btree (company_id);

--
-- Name: ix_stw_objectives_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_objectives_engagement_id ON public.stw_objectives USING btree (engagement_id);

--
-- Name: ix_stw_transitions_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_transitions_engagement_id ON public.stw_transitions USING btree (engagement_id);

--
-- Name: ix_stw_watch_topics_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_stw_watch_topics_engagement_id ON public.stw_watch_topics USING btree (engagement_id);

--
-- Name: ix_value_citations_observation; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_value_citations_observation ON public.value_citations USING btree (observation_id);

--
-- Name: ix_vote_decisions_item_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vote_decisions_item_id ON public.vote_decisions USING btree (item_id);

--
-- Name: ix_vote_items_meeting_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vote_items_meeting_id ON public.vote_items USING btree (meeting_id);

--
-- Name: ix_vote_meetings_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vote_meetings_company_id ON public.vote_meetings USING btree (company_id);

--
-- Name: uq_company_classifications_current; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_company_classifications_current ON public.company_classifications USING btree (company_id, scheme, code) WHERE (valid_to IS NULL);

--
-- Name: uq_company_facts_current; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_company_facts_current ON public.company_facts USING btree (company_id, field_id, period_end, basis) NULLS NOT DISTINCT WHERE (valid_to IS NULL);

--
-- Name: uq_company_identifiers_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_company_identifiers_active ON public.company_identifiers USING btree (scheme, value) WHERE (valid_to IS NULL);

--
-- Name: uq_desk_turns_running; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_desk_turns_running ON public.desk_turns USING btree (chat_id) WHERE (status = 'running'::text);

--
-- Name: uq_refine_turns_running; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_refine_turns_running ON public.refine_turns USING btree (kind, doc_id) WHERE (status = 'running'::text);

--
-- Name: uq_stw_evidence_suggestions_activity_quote; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_stw_evidence_suggestions_activity_quote ON public.stw_evidence_suggestions USING btree (activity_id, quote) WHERE (kind = 'new_commitment'::text);

--
-- Name: uq_stw_evidence_suggestions_item_doc; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_stw_evidence_suggestions_item_doc ON public.stw_evidence_suggestions USING btree (item_kind, item_id, doc_id) WHERE (kind = 'evidence'::text);

--
-- Name: uq_theme_graph_nodes_activity; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_theme_graph_nodes_activity ON public.theme_graph_nodes USING btree (taxonomy_id, taxonomy_version, activity_id) WHERE ((activity_id IS NOT NULL) AND ((status)::text <> 'rejected'::text));

--
-- Name: agent_artifacts agent_artifacts_exploration_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_artifacts
    ADD CONSTRAINT agent_artifacts_exploration_id_fkey FOREIGN KEY (exploration_id) REFERENCES public.agent_explorations(id) ON DELETE CASCADE;

--
-- Name: agent_explorations agent_explorations_source_ask_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_explorations
    ADD CONSTRAINT agent_explorations_source_ask_id_fkey FOREIGN KEY (source_ask_id) REFERENCES public.agent_asks(id);

--
-- Name: backbone_links backbone_links_from_scheme_from_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.backbone_links
    ADD CONSTRAINT backbone_links_from_scheme_from_code_fkey FOREIGN KEY (from_scheme, from_code) REFERENCES public.backbone_codes(scheme, code);

--
-- Name: backbone_links backbone_links_to_scheme_to_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.backbone_links
    ADD CONSTRAINT backbone_links_to_scheme_to_code_fkey FOREIGN KEY (to_scheme, to_code) REFERENCES public.backbone_codes(scheme, code);

--
-- Name: barrier_extractions barrier_extractions_source_document_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_extractions
    ADD CONSTRAINT barrier_extractions_source_document_id_fkey FOREIGN KEY (source_document_id) REFERENCES public.barrier_source_documents(id);

--
-- Name: barrier_facts barrier_facts_document_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.barrier_facts
    ADD CONSTRAINT barrier_facts_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.barrier_documents(id);

--
-- Name: bom_lines bom_lines_bom_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bom_lines
    ADD CONSTRAINT bom_lines_bom_id_fkey FOREIGN KEY (bom_id) REFERENCES public.boms(bom_id);

--
-- Name: boms boms_taxonomy_id_taxonomy_version_node_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.boms
    ADD CONSTRAINT boms_taxonomy_id_taxonomy_version_node_id_fkey FOREIGN KEY (taxonomy_id, taxonomy_version, node_id) REFERENCES public.theme_graph_nodes(taxonomy_id, taxonomy_version, node_id);

--
-- Name: company_classifications company_classifications_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_classifications
    ADD CONSTRAINT company_classifications_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: company_facts company_facts_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: company_facts company_facts_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_decision_id_fkey FOREIGN KEY (decision_id) REFERENCES public.review_decisions(id);

--
-- Name: company_facts company_facts_field_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_field_id_fkey FOREIGN KEY (field_id) REFERENCES public.fields(field_id);

--
-- Name: company_facts company_facts_observation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_observation_id_fkey FOREIGN KEY (observation_id) REFERENCES public.field_observations(id);

--
-- Name: company_facts company_facts_superseded_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_facts
    ADD CONSTRAINT company_facts_superseded_by_fkey FOREIGN KEY (superseded_by) REFERENCES public.company_facts(id);

--
-- Name: company_identifiers company_identifiers_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_identifiers
    ADD CONSTRAINT company_identifiers_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: company_relations company_relations_object_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_relations
    ADD CONSTRAINT company_relations_object_id_fkey FOREIGN KEY (object_id) REFERENCES public.companies(id);

--
-- Name: company_relations company_relations_subject_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_relations
    ADD CONSTRAINT company_relations_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.companies(id);

--
-- Name: data_schema_fields data_schema_fields_field_id_field_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_schema_fields
    ADD CONSTRAINT data_schema_fields_field_id_field_version_fkey FOREIGN KEY (field_id, field_version) REFERENCES public.field_definitions(field_id, version);

--
-- Name: data_schema_fields data_schema_fields_schema_id_schema_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.data_schema_fields
    ADD CONSTRAINT data_schema_fields_schema_id_schema_version_fkey FOREIGN KEY (schema_id, schema_version) REFERENCES public.data_schemas(schema_id, version);

--
-- Name: desk_scope desk_scope_chat_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_scope
    ADD CONSTRAINT desk_scope_chat_id_fkey FOREIGN KEY (chat_id) REFERENCES public.desk_chats(id);

--
-- Name: desk_turns desk_turns_chat_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_turns
    ADD CONSTRAINT desk_turns_chat_id_fkey FOREIGN KEY (chat_id) REFERENCES public.desk_chats(id);

--
-- Name: desk_uploads desk_uploads_chat_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.desk_uploads
    ADD CONSTRAINT desk_uploads_chat_id_fkey FOREIGN KEY (chat_id) REFERENCES public.desk_chats(id);

--
-- Name: document_chunks document_chunks_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT document_chunks_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.document_sections(section_id);

--
-- Name: documents documents_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: documents documents_supersedes_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_supersedes_fkey FOREIGN KEY (supersedes) REFERENCES public.documents(doc_id);

--
-- Name: field_definitions field_definitions_field_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_definitions
    ADD CONSTRAINT field_definitions_field_id_fkey FOREIGN KEY (field_id) REFERENCES public.fields(field_id);

--
-- Name: field_observations field_observations_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: field_observations field_observations_field_id_field_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_field_id_field_version_fkey FOREIGN KEY (field_id, field_version) REFERENCES public.field_definitions(field_id, version);

--
-- Name: field_observations field_observations_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.source_loads(load_id);

--
-- Name: field_observations field_observations_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: field_observations field_observations_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.field_observations
    ADD CONSTRAINT field_observations_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.data_sources(source_id);

--
-- Name: fields fields_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fields
    ADD CONSTRAINT fields_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.data_sources(source_id);

--
-- Name: agent_explorations fk_agent_explorations_final_artifact_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_explorations
    ADD CONSTRAINT fk_agent_explorations_final_artifact_id FOREIGN KEY (final_artifact_id) REFERENCES public.agent_artifacts(artifact_id);

--
-- Name: fact_events fk_fact_events_company_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fact_events
    ADD CONSTRAINT fk_fact_events_company_id FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: holdings fk_holdings_company_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holdings
    ADD CONSTRAINT fk_holdings_company_id FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: published_facts fk_published_facts_company_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.published_facts
    ADD CONSTRAINT fk_published_facts_company_id FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: releases fk_releases_company_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.releases
    ADD CONSTRAINT fk_releases_company_id FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: securities fk_securities_company_uuid; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.securities
    ADD CONSTRAINT fk_securities_company_uuid FOREIGN KEY (company_uuid) REFERENCES public.companies(id);

--
-- Name: security_resolutions fk_security_resolutions_company_uuid; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_resolutions
    ADD CONSTRAINT fk_security_resolutions_company_uuid FOREIGN KEY (company_uuid) REFERENCES public.companies(id);

--
-- Name: holdings holdings_security_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holdings
    ADD CONSTRAINT holdings_security_id_fkey FOREIGN KEY (security_id) REFERENCES public.securities(security_id);

--
-- Name: provider_metric_codes provider_metric_codes_field_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.provider_metric_codes
    ADD CONSTRAINT provider_metric_codes_field_id_fkey FOREIGN KEY (field_id) REFERENCES public.fields(field_id);

--
-- Name: provider_metric_codes provider_metric_codes_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.provider_metric_codes
    ADD CONSTRAINT provider_metric_codes_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.data_sources(source_id);

--
-- Name: published_facts published_facts_release_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.published_facts
    ADD CONSTRAINT published_facts_release_id_fkey FOREIGN KEY (release_id) REFERENCES public.releases(release_id);

--
-- Name: published_facts published_facts_superseded_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.published_facts
    ADD CONSTRAINT published_facts_superseded_by_fkey FOREIGN KEY (superseded_by) REFERENCES public.published_facts(fact_id);

--
-- Name: research_plan_calls research_plan_calls_plan_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plan_calls
    ADD CONSTRAINT research_plan_calls_plan_id_fkey FOREIGN KEY (plan_id) REFERENCES public.research_plans(id) ON DELETE CASCADE;

--
-- Name: research_plans research_plans_source_ask_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plans
    ADD CONSTRAINT research_plans_source_ask_id_fkey FOREIGN KEY (source_ask_id) REFERENCES public.agent_asks(id);

--
-- Name: research_plans research_plans_source_exploration_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.research_plans
    ADD CONSTRAINT research_plans_source_exploration_id_fkey FOREIGN KEY (source_exploration_id) REFERENCES public.agent_explorations(id);

--
-- Name: review_cosigns review_cosigns_review_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_cosigns
    ADD CONSTRAINT review_cosigns_review_item_id_fkey FOREIGN KEY (review_item_id) REFERENCES public.review_items(id);

--
-- Name: review_cosigns review_cosigns_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_cosigns
    ADD CONSTRAINT review_cosigns_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: review_decisions review_decisions_review_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_review_item_id_fkey FOREIGN KEY (review_item_id) REFERENCES public.review_items(id);

--
-- Name: review_decisions review_decisions_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: review_item_observations review_item_observations_observation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_item_observations
    ADD CONSTRAINT review_item_observations_observation_id_fkey FOREIGN KEY (observation_id) REFERENCES public.field_observations(id);

--
-- Name: review_item_observations review_item_observations_review_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_item_observations
    ADD CONSTRAINT review_item_observations_review_item_id_fkey FOREIGN KEY (review_item_id) REFERENCES public.review_items(id);

--
-- Name: review_items review_items_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_items
    ADD CONSTRAINT review_items_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: review_items review_items_observation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_items
    ADD CONSTRAINT review_items_observation_id_fkey FOREIGN KEY (observation_id) REFERENCES public.field_observations(id);

--
-- Name: review_items review_items_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_items
    ADD CONSTRAINT review_items_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: rfp_questions rfp_questions_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rfp_questions
    ADD CONSTRAINT rfp_questions_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rfp_projects(id);

--
-- Name: run_companies run_companies_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_companies
    ADD CONSTRAINT run_companies_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: run_companies run_companies_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_companies
    ADD CONSTRAINT run_companies_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: run_errors run_errors_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_errors
    ADD CONSTRAINT run_errors_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: run_errors run_errors_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_errors
    ADD CONSTRAINT run_errors_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: run_held_documents run_held_documents_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_held_documents
    ADD CONSTRAINT run_held_documents_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: run_held_documents run_held_documents_doc_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_held_documents
    ADD CONSTRAINT run_held_documents_doc_id_fkey FOREIGN KEY (doc_id) REFERENCES public.documents(doc_id);

--
-- Name: run_held_documents run_held_documents_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_held_documents
    ADD CONSTRAINT run_held_documents_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: run_results run_results_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_results
    ADD CONSTRAINT run_results_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);

--
-- Name: run_results run_results_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.run_results
    ADD CONSTRAINT run_results_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.runs(run_id);

--
-- Name: sandbox_execution_calls sandbox_execution_calls_token_sha256_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sandbox_execution_calls
    ADD CONSTRAINT sandbox_execution_calls_token_sha256_fkey FOREIGN KEY (token_sha256) REFERENCES public.sandbox_executions(token_sha256) ON DELETE CASCADE;

--
-- Name: securities securities_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.securities
    ADD CONSTRAINT securities_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.legacy_companies(company_id);

--
-- Name: source_loads source_loads_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_loads
    ADD CONSTRAINT source_loads_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.data_sources(source_id);

--
-- Name: stw_activities stw_activities_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_activities
    ADD CONSTRAINT stw_activities_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: stw_activities stw_activities_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_activities
    ADD CONSTRAINT stw_activities_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES public.stw_objectives(objective_id);

--
-- Name: stw_commitments stw_commitments_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_commitments
    ADD CONSTRAINT stw_commitments_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: stw_commitments stw_commitments_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_commitments
    ADD CONSTRAINT stw_commitments_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES public.stw_objectives(objective_id);

--
-- Name: stw_contacts stw_contacts_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_contacts
    ADD CONSTRAINT stw_contacts_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.stw_companies(company_id);

--
-- Name: stw_engagements stw_engagements_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_engagements
    ADD CONSTRAINT stw_engagements_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.stw_companies(company_id);

--
-- Name: stw_evidence_suggestions stw_evidence_suggestions_activity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_evidence_suggestions
    ADD CONSTRAINT stw_evidence_suggestions_activity_id_fkey FOREIGN KEY (activity_id) REFERENCES public.stw_activities(activity_id);

--
-- Name: stw_evidence_suggestions stw_evidence_suggestions_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_evidence_suggestions
    ADD CONSTRAINT stw_evidence_suggestions_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.stw_companies(company_id);

--
-- Name: stw_evidence_suggestions stw_evidence_suggestions_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_evidence_suggestions
    ADD CONSTRAINT stw_evidence_suggestions_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: stw_objectives stw_objectives_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_objectives
    ADD CONSTRAINT stw_objectives_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: stw_objectives stw_objectives_follows_objective_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_objectives
    ADD CONSTRAINT stw_objectives_follows_objective_id_fkey FOREIGN KEY (follows_objective_id) REFERENCES public.stw_objectives(objective_id);

--
-- Name: stw_transitions stw_transitions_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_transitions
    ADD CONSTRAINT stw_transitions_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: stw_watch_topics stw_watch_topics_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stw_watch_topics
    ADD CONSTRAINT stw_watch_topics_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.stw_engagements(engagement_id);

--
-- Name: theme_graph_edges theme_graph_edges_taxonomy_id_taxonomy_version_from_node_i_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_edges
    ADD CONSTRAINT theme_graph_edges_taxonomy_id_taxonomy_version_from_node_i_fkey FOREIGN KEY (taxonomy_id, taxonomy_version, from_node_id) REFERENCES public.theme_graph_nodes(taxonomy_id, taxonomy_version, node_id);

--
-- Name: theme_graph_edges theme_graph_edges_taxonomy_id_taxonomy_version_to_node_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_edges
    ADD CONSTRAINT theme_graph_edges_taxonomy_id_taxonomy_version_to_node_id_fkey FOREIGN KEY (taxonomy_id, taxonomy_version, to_node_id) REFERENCES public.theme_graph_nodes(taxonomy_id, taxonomy_version, node_id);

--
-- Name: theme_graph_nodes theme_graph_nodes_taxonomy_id_taxonomy_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_graph_nodes
    ADD CONSTRAINT theme_graph_nodes_taxonomy_id_taxonomy_version_fkey FOREIGN KEY (taxonomy_id, taxonomy_version) REFERENCES public.theme_graphs(taxonomy_id, taxonomy_version);

--
-- Name: theme_knowledge_entries theme_knowledge_entries_taxonomy_id_taxonomy_version_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_knowledge_entries
    ADD CONSTRAINT theme_knowledge_entries_taxonomy_id_taxonomy_version_fkey FOREIGN KEY (taxonomy_id, taxonomy_version) REFERENCES public.theme_graphs(taxonomy_id, taxonomy_version);

--
-- Name: theme_knowledge_entries theme_knowledge_entries_taxonomy_id_taxonomy_version_node__fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.theme_knowledge_entries
    ADD CONSTRAINT theme_knowledge_entries_taxonomy_id_taxonomy_version_node__fkey FOREIGN KEY (taxonomy_id, taxonomy_version, node_id) REFERENCES public.theme_graph_nodes(taxonomy_id, taxonomy_version, node_id);

--
-- Name: value_citations value_citations_doc_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.value_citations
    ADD CONSTRAINT value_citations_doc_id_fkey FOREIGN KEY (doc_id) REFERENCES public.documents(doc_id);

--
-- Name: value_citations value_citations_observation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.value_citations
    ADD CONSTRAINT value_citations_observation_id_fkey FOREIGN KEY (observation_id) REFERENCES public.field_observations(id);

--
-- Name: vote_decisions vote_decisions_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_decisions
    ADD CONSTRAINT vote_decisions_item_id_fkey FOREIGN KEY (item_id) REFERENCES public.vote_items(item_id);

--
-- Name: vote_items vote_items_meeting_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_items
    ADD CONSTRAINT vote_items_meeting_id_fkey FOREIGN KEY (meeting_id) REFERENCES public.vote_meetings(meeting_id);

--
-- Name: vote_meetings vote_meetings_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vote_meetings
    ADD CONSTRAINT vote_meetings_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.stw_companies(company_id);

--
-- PostgreSQL database dump complete
--

