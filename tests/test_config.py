"""Testes da leitura dos arquivos de configuração (formas de pagamento)."""

import json
from pathlib import Path

import pytest

from revgas_chatbot.config import carregar_pagamentos

CONFIG = Path(__file__).resolve().parent.parent / "config"


def test_pagamentos_reais_sao_os_cinco_escolhidos():
    assert carregar_pagamentos(CONFIG / "pagamentos.json") == {
        "PIX",
        "MONEY",
        "CARTAO_DE_DEBITO",
        "CARTAO_DE_CREDITO",
        "VALEGAS",
    }


def test_forma_de_pagamento_desconhecida_da_api_e_recusada(tmp_path):
    arquivo = tmp_path / "pagamentos.json"
    arquivo.write_text(json.dumps(["PIX", "FIADO"]))
    with pytest.raises(ValueError):
        carregar_pagamentos(arquivo)
