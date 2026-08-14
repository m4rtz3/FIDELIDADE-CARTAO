"""
Confere o cache de saldo contra o ledger.

    python -m scripts.reconciliar            # so relata
    python -m scripts.reconciliar --corrigir # relata e corrige
    python -m scripts.reconciliar --dias 7   # so cartoes mexidos na ultima semana

POR QUE ISTO EXISTE

`customer_cards.stamp_balance` e cache. A verdade e `sum(stamp_events.delta)`,
e o servico reescreve o cache na mesma transacao do carimbo — entao em
operacao normal os dois nunca divergem.

Divergencia significa que algo saiu do caminho normal: alguem editou o banco a
mao, uma migration mexeu em dados, ou existe um bug que grava o cache sem
passar pelo ledger. Nenhum desses aparece sozinho; sem esta verificacao,
descobre-se pelo cliente reclamando que perdeu selos.

O ledger e append-only e protegido por trigger, entao ele e sempre a fonte da
verdade — a correcao ajusta o cache, nunca o contrario.

EM PRODUCAO
    Rode uma vez por dia, fora do horario de pico. No cron:
        0 4 * * *  cd /app && python -m scripts.reconciliar --corrigir >> /var/log/reconciliar.log
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, text

from app.core.config import get_settings

# Conecta como a role DONA: precisa varrer TODAS as lojas, e a role da
# aplicacao (sob RLS) so enxerga uma por vez.
engine = create_engine(get_settings().sync_dsn, future=True)


CONSULTA = """
    SELECT c.id,
           c.tenant_id,
           t.trade_name,
           c.stamp_balance                              AS cache,
           coalesce(sum(e.delta), 0)                    AS ledger,
           c.status,
           v.stamp_goal,
           c.last_stamped_at
    FROM customer_cards c
    JOIN tenants t                ON t.id = c.tenant_id
    JOIN card_template_versions v ON v.id = c.template_version_id
    LEFT JOIN stamp_events e      ON e.card_id = c.id
    {filtro}
    GROUP BY c.id, c.tenant_id, t.trade_name, c.stamp_balance, c.status, v.stamp_goal
    HAVING c.stamp_balance <> coalesce(sum(e.delta), 0)
    ORDER BY abs(c.stamp_balance - coalesce(sum(e.delta), 0)) DESC
"""


def divergentes(conn, dias: int | None):
    filtro = ""
    params: dict = {}
    if dias is not None:
        filtro = "WHERE c.updated_at >= :desde"
        params["desde"] = datetime.now(UTC) - timedelta(days=dias)
    return conn.execute(text(CONSULTA.format(filtro=filtro)), params).all()


def status_correto(saldo: int, meta: int, atual: str) -> str | None:
    """
    O status precisa acompanhar o saldo corrigido.

    So mexemos entre `active` e `completed`. `redeemed` e `expired` sao
    decisoes de negocio ja tomadas — corrigir saldo nao pode desfazer um
    premio entregue.
    """
    if atual in ("redeemed", "expired"):
        return None
    esperado = "completed" if saldo >= meta else "active"
    return esperado if esperado != atual else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Confere o cache de saldo contra o ledger.")
    parser.add_argument("--corrigir", action="store_true", help="aplica as correcoes")
    parser.add_argument("--dias", type=int, default=None, help="so cartoes mexidos nos ultimos N dias")
    args = parser.parse_args()

    with engine.begin() as conn:
        linhas = divergentes(conn, args.dias)

        total = conn.execute(text("SELECT count(*) FROM customer_cards")).scalar_one()
        escopo = f"ultimos {args.dias} dias" if args.dias else "todos"
        print(f"\nCartoes verificados: {total} ({escopo})")

        if not linhas:
            print("Nenhuma divergencia entre cache e ledger.\n")
            return

        print(f"\n{len(linhas)} divergencia(s):\n")
        print(f"  {'LOJA':<22} {'CARTAO':<38} {'CACHE':>6} {'LEDGER':>7} {'DIF':>5}")
        print("  " + "-" * 82)
        for r in linhas:
            print(
                f"  {r.trade_name[:22]:<22} {str(r.id):<38} "
                f"{r.cache:>6} {r.ledger:>7} {r.ledger - r.cache:>+5}"
            )

        if not args.corrigir:
            print(
                "\nNada foi alterado. Rode com --corrigir para ajustar o cache.\n"
                "O ledger e append-only: a correcao ajusta o CACHE, nunca o historico.\n"
            )
            sys.exit(1)

        print("\nCorrigindo...")
        ajustes = 0
        status_ajustados = 0

        for r in linhas:
            conn.execute(
                text("UPDATE customer_cards SET stamp_balance = :s WHERE id = :id"),
                {"s": r.ledger, "id": r.id},
            )
            ajustes += 1

            novo = status_correto(r.ledger, r.stamp_goal, r.status)
            if novo:
                conn.execute(
                    text(
                        "UPDATE customer_cards SET status = :st, "
                        "completed_at = CASE WHEN :st = 'completed' "
                        "THEN coalesce(completed_at, now()) ELSE NULL END "
                        "WHERE id = :id"
                    ),
                    {"st": novo, "id": r.id},
                )
                status_ajustados += 1
                print(f"  {r.id}: saldo {r.cache} -> {r.ledger}, status {r.status} -> {novo}")
            else:
                print(f"  {r.id}: saldo {r.cache} -> {r.ledger}")

        print(f"\n{ajustes} saldo(s) e {status_ajustados} status corrigidos.\n")


if __name__ == "__main__":
    main()
