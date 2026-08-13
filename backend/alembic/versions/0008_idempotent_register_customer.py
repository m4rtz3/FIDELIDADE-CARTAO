"""make app_register_customer idempotent

Revision ID: 0008
Revises: 0003

This migration replaces the `app_register_customer` function with an
idempotent implementation: it attempts to insert a new customer and, on
unique-constraint violations, returns the existing customer's id (preferring
phone lookup, then email). This removes races that surfaced as 500 errors
when two concurrent requests attempted to register the same phone/email.
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_register_customer(
            p_phone_e164   text DEFAULT NULL,
            p_email        text DEFAULT NULL,
            p_display_name text DEFAULT NULL
        ) RETURNS uuid
        LANGUAGE plpgsql AS $$
        DECLARE
            v_customer_id uuid := gen_random_uuid();
            v_existing uuid;
        BEGIN
            -- Set a per-transaction scope so RLS policies behave as expected
            PERFORM set_config('app.customer_id', v_customer_id::text, true);

            BEGIN
                INSERT INTO customers (id, phone_e164, email, display_name)
                VALUES (v_customer_id, p_phone_e164, p_email, p_display_name);
                RETURN v_customer_id;
            EXCEPTION WHEN unique_violation THEN
                -- Try to find the existing record by phone first, then email.
                IF p_phone_e164 IS NOT NULL THEN
                    SELECT id INTO v_existing FROM customers WHERE phone_e164 = p_phone_e164 LIMIT 1;
                    IF v_existing IS NOT NULL THEN
                        RETURN v_existing;
                    END IF;
                END IF;
                IF p_email IS NOT NULL THEN
                    SELECT id INTO v_existing FROM customers WHERE email = p_email LIMIT 1;
                    IF v_existing IS NOT NULL THEN
                        RETURN v_existing;
                    END IF;
                END IF;
                -- If we couldn't find it, re-raise to signal an unexpected problem
                RAISE;
            END;
        END;
        $$;
        """
    )


def downgrade() -> None:
    # Revert to the previous (non-idempotent) implementation
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_register_customer(
            p_phone_e164   text DEFAULT NULL,
            p_email        text DEFAULT NULL,
            p_display_name text DEFAULT NULL
        ) RETURNS uuid
        LANGUAGE plpgsql AS $$
        DECLARE
            v_customer_id uuid := gen_random_uuid();
        BEGIN
            PERFORM set_config('app.customer_id', v_customer_id::text, true);

            INSERT INTO customers (id, phone_e164, email, display_name)
            VALUES (v_customer_id, p_phone_e164, p_email, p_display_name);

            RETURN v_customer_id;
        END;
        $$;
        """
    )
