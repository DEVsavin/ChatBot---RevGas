"""Leitura dos arquivos de configuração em `config/`.

- `pagamentos.json`: formas de pagamento aceitas (valores de `payment_type`).
"""

from __future__ import annotations

import json
from pathlib import Path

# Valores de `payment_type` aceitos pela API (doc do POST /sales).
TIPOS_DE_PAGAMENTO_DA_API = frozenset(
    {
        "MONEY", "WALLET", "BANKDRAFT", "FETLOCK", "VISA", "MASTER", "HIPER",
        "CREDISHOP", "VALEGAS", "ELO", "CARTAO_DE_CREDITO", "CARTAO_OUTRO",
        "CREDITO_CLIENTE", "CARTAO_DE_DEBITO", "CARTAO_REVGAS", "PIX",
        "TRANSFERENCIA_BANCARIA",
    }
)


def carregar_pagamentos(caminho: Path) -> set[str]:
    tipos = set(json.loads(Path(caminho).read_text(encoding="utf-8")))
    desconhecidos = tipos - TIPOS_DE_PAGAMENTO_DA_API
    if desconhecidos:
        raise ValueError(f"formas de pagamento que a API não conhece: {sorted(desconhecidos)}")
    return tipos
