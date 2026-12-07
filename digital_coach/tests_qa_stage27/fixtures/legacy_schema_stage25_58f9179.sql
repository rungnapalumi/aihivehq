

CREATE TYPE public.messagestatus AS ENUM (
    'processed',
    'failed',
    'crisis_routed'
);

CREATE TYPE public.paymentstatus AS ENUM (
    'pending',
    'successful',
    'failed',
    'expired',
    'cancelled',
    'refunded'
);

CREATE TABLE public.ai_usage_logs (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    call_type character varying(32) NOT NULL,
    model character varying(64) NOT NULL,
    prompt_tokens integer NOT NULL,
    completion_tokens integer NOT NULL,
    estimated_cost_usd double precision NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.analytics_events (
    id uuid NOT NULL,
    user_id uuid,
    event_name character varying(64) NOT NULL,
    properties jsonb,
    utm_channel character varying(64),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.auth_rate_limits (
    key character varying(400) NOT NULL,
    attempt_count integer NOT NULL,
    window_start timestamp with time zone NOT NULL
);

CREATE TABLE public.coaching_messages (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    role character varying(16) NOT NULL,
    user_text text,
    assistant_text text,
    status public.messagestatus NOT NULL,
    credit_deducted boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.coaching_sessions (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    entitlement_id uuid NOT NULL,
    mode_slug character varying(64) NOT NULL,
    locale character varying(8) NOT NULL,
    finished_early boolean NOT NULL,
    summary_json jsonb,
    satisfaction_rating integer,
    reported_benefit text,
    session_spend_usd double precision NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.entitlements (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    payment_order_id uuid NOT NULL,
    messages_total integer NOT NULL,
    messages_remaining integer NOT NULL,
    mode_slug character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.magic_link_tokens (
    id uuid NOT NULL,
    email character varying(320) NOT NULL,
    token_hash character varying(128) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.payment_orders (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    external_order_id character varying(64) NOT NULL,
    amount_satang integer NOT NULL,
    currency character varying(8) NOT NULL,
    source_type character varying(32) NOT NULL,
    status public.paymentstatus NOT NULL,
    omise_charge_id character varying(64),
    promptpay_qr_uri text,
    is_test boolean NOT NULL,
    mode_slug character varying(64) NOT NULL,
    utm_channel character varying(64),
    utm_payload jsonb,
    provider character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.payment_webhook_events (
    id uuid NOT NULL,
    provider character varying(32) NOT NULL,
    event_id character varying(128) NOT NULL,
    payload jsonb NOT NULL,
    processed_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.spend_budgets (
    id integer NOT NULL,
    cumulative_spend_usd double precision NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.users (
    id uuid NOT NULL,
    email character varying(320) NOT NULL,
    locale character varying(8) NOT NULL,
    privacy_consent_at timestamp with time zone,
    ai_disclosure_consent_at timestamp with time zone,
    analytics_consent_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.ai_usage_logs
    ADD CONSTRAINT ai_usage_logs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.analytics_events
    ADD CONSTRAINT analytics_events_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.auth_rate_limits
    ADD CONSTRAINT auth_rate_limits_pkey PRIMARY KEY (key);

ALTER TABLE ONLY public.coaching_messages
    ADD CONSTRAINT coaching_messages_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.coaching_sessions
    ADD CONSTRAINT coaching_sessions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.entitlements
    ADD CONSTRAINT entitlements_payment_order_id_key UNIQUE (payment_order_id);

ALTER TABLE ONLY public.entitlements
    ADD CONSTRAINT entitlements_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.magic_link_tokens
    ADD CONSTRAINT magic_link_tokens_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.magic_link_tokens
    ADD CONSTRAINT magic_link_tokens_token_hash_key UNIQUE (token_hash);

ALTER TABLE ONLY public.payment_orders
    ADD CONSTRAINT payment_orders_omise_charge_id_key UNIQUE (omise_charge_id);

ALTER TABLE ONLY public.payment_orders
    ADD CONSTRAINT payment_orders_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.payment_webhook_events
    ADD CONSTRAINT payment_webhook_events_event_id_key UNIQUE (event_id);

ALTER TABLE ONLY public.payment_webhook_events
    ADD CONSTRAINT payment_webhook_events_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.spend_budgets
    ADD CONSTRAINT spend_budgets_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.coaching_messages
    ADD CONSTRAINT uq_session_idempotency UNIQUE (session_id, idempotency_key);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);

CREATE INDEX ix_ai_usage_logs_session_id ON public.ai_usage_logs USING btree (session_id);

CREATE INDEX ix_analytics_events_event_name ON public.analytics_events USING btree (event_name);

CREATE INDEX ix_coaching_messages_session_id ON public.coaching_messages USING btree (session_id);

CREATE INDEX ix_coaching_sessions_entitlement_id ON public.coaching_sessions USING btree (entitlement_id);

CREATE INDEX ix_coaching_sessions_user_id ON public.coaching_sessions USING btree (user_id);

CREATE INDEX ix_entitlements_user_id ON public.entitlements USING btree (user_id);

CREATE INDEX ix_magic_link_tokens_email ON public.magic_link_tokens USING btree (email);

CREATE UNIQUE INDEX ix_payment_orders_external_order_id ON public.payment_orders USING btree (external_order_id);

CREATE INDEX ix_payment_orders_user_id ON public.payment_orders USING btree (user_id);

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);

ALTER TABLE ONLY public.ai_usage_logs
    ADD CONSTRAINT ai_usage_logs_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.coaching_sessions(id);

ALTER TABLE ONLY public.coaching_messages
    ADD CONSTRAINT coaching_messages_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.coaching_sessions(id);

ALTER TABLE ONLY public.coaching_sessions
    ADD CONSTRAINT coaching_sessions_entitlement_id_fkey FOREIGN KEY (entitlement_id) REFERENCES public.entitlements(id);

ALTER TABLE ONLY public.coaching_sessions
    ADD CONSTRAINT coaching_sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.entitlements
    ADD CONSTRAINT entitlements_payment_order_id_fkey FOREIGN KEY (payment_order_id) REFERENCES public.payment_orders(id);

ALTER TABLE ONLY public.entitlements
    ADD CONSTRAINT entitlements_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.payment_orders
    ADD CONSTRAINT payment_orders_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);


