"""
Prova de que o isolamento entre lojas mora no BANCO, não só no código.

Roda contra um banco já migrado (alembic upgrade head):
    python -m scripts.test_isolation

Tudo acontece numa transação só, que é revertida no fim — não suja o banco.
Tentativas que DEVEM falhar rodam dentro de savepoint, senão o erro derrubaria
a transação inteira.
"""

from __future__ import annotations

import uuid

from sqlalchemy import create_engine, text

from app.core.config import get_settings

# Conecta com a role da APLICACAO, nao com a dona das tabelas.
# Testar isolamento usando o dono (ou pior, um superuser) daria falso positivo:
# o Postgres ignora policies para superuser, entao o teste passaria mesmo com o
# RLS desligado. O que importa e o que a aplicacao enxerga em runtime.
settings = get_settings()
DSN = settings.database_url.replace("+asyncpg", "+psycopg")
engine = create_engine(DSN, future=True)

failures: list[str] = []


def check(label: str, condition: bool) -> None:
    print(("  [ok] " if condition else "  [FALHOU] ") + label)
    if not condition:
        failures.append(label)


def scope(conn, tenant=None, customer=None) -> None:
    """Define o sujeito da transação (loja e/ou cliente)."""
    conn.execute(
        text(
            "SELECT set_config('app.tenant_id', :t, true), "
            "       set_config('app.customer_id', :c, true)"
        ),
        {"t": str(tenant) if tenant else "", "c": str(customer) if customer else ""},
    )


def blocked(conn, sql: str, params: dict | None = None) -> bool:
    """True se a operação foi barrada (exceção ou zero linhas afetadas)."""
    sp = conn.begin_nested()
    try:
        rows = conn.execute(text(sql), params or {}).rowcount
        sp.commit()
        return rows == 0
    except Exception:
        sp.rollback()
        return True


def main() -> None:
    conn = engine.connect()
    trans = conn.begin()
    try:
        # ------------------------------------------------------------------
        # Seed: duas lojas concorrentes e um cliente
        # ------------------------------------------------------------------
        scope(conn)
        donos = {}
        for nome in ("x", "y"):
            donos[nome] = conn.execute(
                text(
                    "INSERT INTO users (email, full_name, password_hash) "
                    "VALUES (:e, :n, 'hash') RETURNING id"
                ),
                {"e": f"{nome}-{uuid.uuid4().hex[:8]}@ex.com", "n": f"Dono {nome.upper()}"},
            ).scalar_one()

        loja_x = conn.execute(
            text("SELECT app_signup_tenant(:c, 'Cafe X LTDA', 'Cafe X', :s, :u)"),
            {"c": uuid.uuid4().hex[:14], "s": f"cafe-x-{uuid.uuid4().hex[:6]}", "u": donos["x"]},
        ).scalar_one()
        loja_y = conn.execute(
            text("SELECT app_signup_tenant(:c, 'Padaria Y LTDA', 'Padaria Y', :s, :u)"),
            {"c": uuid.uuid4().hex[:14], "s": f"pad-y-{uuid.uuid4().hex[:6]}", "u": donos["y"]},
        ).scalar_one()
        cliente = conn.execute(
            text("SELECT app_register_customer(:p, NULL, 'Cliente Teste')"),
            {"p": f"+5511{uuid.uuid4().int % 10**9:09d}"},
        ).scalar_one()

        ids = {}
        for nome, tenant in (("x", loja_x), ("y", loja_y)):
            scope(conn, tenant=tenant)
            tpl = conn.execute(
                text("INSERT INTO card_templates (tenant_id, name) VALUES (:t, :n) RETURNING id"),
                {"t": tenant, "n": f"Cartao {nome.upper()}"},
            ).scalar_one()
            ver = conn.execute(
                text(
                    "INSERT INTO card_template_versions "
                    "(template_id, tenant_id, version_no, status, reward_label, "
                    " enrollment_code, stamp_goal) "
                    "VALUES (:tpl, :t, 1, 'published', 'Um cafe gratis', :code, 10) "
                    "RETURNING id"
                ),
                {
                    "tpl": tpl,
                    "t": tenant,
                    "code": f"{nome.upper()}{uuid.uuid4().hex[:8]}",
                },
            ).scalar_one()
            ids[nome] = (tpl, ver)

        # ------------------------------------------------------------------
        print("\n== Isolamento entre lojas ==")
        scope(conn, tenant=loja_x)
        alvo_y = ids["y"][0]

        check(
            "loja X ve apenas os proprios templates",
            conn.execute(text("SELECT count(*) FROM card_templates")).scalar_one() == 1,
        )
        check(
            "loja X NAO le template da loja Y mesmo com o UUID em maos",
            conn.execute(
                text("SELECT count(*) FROM card_templates WHERE id = :id"), {"id": alvo_y}
            ).scalar_one()
            == 0,
        )
        check(
            "loja X NAO altera template da loja Y",
            blocked(conn, "UPDATE card_templates SET name = 'invadido' WHERE id = :id", {"id": alvo_y}),
        )
        check(
            "loja X NAO apaga template da loja Y",
            blocked(conn, "DELETE FROM card_templates WHERE id = :id", {"id": alvo_y}),
        )
        check(
            "loja X NAO forja tenant_id da loja Y num INSERT (WITH CHECK)",
            blocked(
                conn,
                "INSERT INTO card_templates (tenant_id, name) VALUES (:t, 'cavalo de troia')",
                {"t": loja_y},
            ),
        )
        check(
            "loja X NAO ve os carimbos da loja Y",
            conn.execute(
                text("SELECT count(*) FROM stamp_events WHERE tenant_id = :t"), {"t": loja_y}
            ).scalar_one()
            == 0,
        )

        # ------------------------------------------------------------------
        print("\n== Fail closed ==")
        scope(conn)
        check(
            "sem app.tenant_id nem app.customer_id, nada vaza",
            conn.execute(text("SELECT count(*) FROM card_templates")).scalar_one() == 0
            and conn.execute(text("SELECT count(*) FROM customer_cards")).scalar_one() == 0,
        )

        # ------------------------------------------------------------------
        print("\n== Ledger append-only ==")
        scope(conn, tenant=loja_x)
        card = conn.execute(
            text(
                "INSERT INTO customer_cards (tenant_id, customer_id, template_version_id) "
                "VALUES (:t, :c, :v) RETURNING id"
            ),
            {"t": loja_x, "c": cliente, "v": ids["x"][1]},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO stamp_events (card_id, tenant_id, seq, delta, source, idempotency_key) "
                "VALUES (:c, :t, 1, 1, 'manual', :k)"
            ),
            {"c": card, "t": loja_x, "k": uuid.uuid4().hex},
        )

        check(
            "UPDATE em stamp_events e bloqueado por trigger",
            blocked(conn, "UPDATE stamp_events SET delta = 99 WHERE card_id = :c", {"c": card}),
        )
        check(
            "DELETE em stamp_events e bloqueado por trigger",
            blocked(conn, "DELETE FROM stamp_events WHERE card_id = :c", {"c": card}),
        )

        sp = conn.begin_nested()
        conn.execute(
            text(
                "INSERT INTO stamp_events (card_id, tenant_id, seq, delta, source, idempotency_key) "
                "VALUES (:c, :t, 2, 1, 'manual', 'chave-repetida')"
            ),
            {"c": card, "t": loja_x},
        )
        check(
            "idempotency_key repetida no mesmo tenant e rejeitada",
            blocked(
                conn,
                "INSERT INTO stamp_events (card_id, tenant_id, seq, delta, source, idempotency_key) "
                "VALUES (:c, :t, 3, 1, 'manual', 'chave-repetida')",
                {"c": card, "t": loja_x},
            ),
        )
        check(
            "seq duplicado no mesmo cartao e rejeitado (carimbo concorrente)",
            blocked(
                conn,
                "INSERT INTO stamp_events (card_id, tenant_id, seq, delta, source, idempotency_key) "
                "VALUES (:c, :t, 2, 1, 'manual', :k)",
                {"c": card, "t": loja_x, "k": uuid.uuid4().hex},
            ),
        )
        sp.rollback()

        check(
            "estorno via delta negativo continua permitido",
            not blocked(
                conn,
                "INSERT INTO stamp_events (card_id, tenant_id, seq, delta, source, idempotency_key) "
                "VALUES (:c, :t, 2, -1, 'adjustment', :k)",
                {"c": card, "t": loja_x, "k": uuid.uuid4().hex},
            ),
        )

        # ------------------------------------------------------------------
        print("\n== Versao publicada congelada ==")
        check(
            "versao publicada nao aceita mudanca de regra",
            blocked(
                conn,
                "UPDATE card_template_versions SET stamp_goal = 3 WHERE id = :v",
                {"v": ids["x"][1]},
            ),
        )
        check(
            "versao publicada pode ser arquivada",
            not blocked(
                conn,
                "UPDATE card_template_versions SET status = 'archived' WHERE id = :v",
                {"v": ids["x"][1]},
            ),
        )

        # ------------------------------------------------------------------
        print("\n== Cliente final ==")
        scope(conn, customer=cliente)
        check(
            "cliente ve o proprio cartao sem precisar de app.tenant_id",
            conn.execute(text("SELECT count(*) FROM customer_cards")).scalar_one() == 1,
        )
        check(
            "cliente ve o proprio historico de carimbos",
            conn.execute(text("SELECT count(*) FROM stamp_events")).scalar_one() >= 1,
        )

        scope(conn, customer=uuid.uuid4())
        check(
            "outro cliente NAO ve o cartao alheio",
            conn.execute(text("SELECT count(*) FROM customer_cards")).scalar_one() == 0,
        )
        check(
            "outro cliente NAO ve carimbos alheios",
            conn.execute(text("SELECT count(*) FROM stamp_events")).scalar_one() == 0,
        )

        scope(conn)
        check(
            "QR de adesao e legivel publicamente (sem escopo nenhum)",
            conn.execute(
                text(
                    "SELECT count(*) FROM card_template_versions "
                    "WHERE status = 'published' AND enrollment_code IS NOT NULL"
                )
            ).scalar_one()
            >= 1,
        )
    finally:
        trans.rollback()
        conn.close()

    print()
    if failures:
        print(f"{len(failures)} verificacao(oes) falharam.")
        raise SystemExit(1)
    print("Todas as verificacoes passaram.")


if __name__ == "__main__":
    main()
