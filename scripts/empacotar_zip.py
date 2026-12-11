#!/usr/bin/env python3
"""Valida o site gerado e cria o pacote ZIP limpo para publicação no GitHub Pages."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_ZIP = BASE_DIR.parent / "teresacorretora-site.zip"
EXCLUDE_DIRS = {".venv", "venv", "raw_ig", "__pycache__", ".git", ".pytest_cache"}
EXCLUDE_FILES = {".env"}


def main() -> int:
    html = (BASE_DIR / "index.html").read_text(encoding="utf-8")

    # Garante remoção dos posts indisponíveis
    indisponiveis = json.loads((BASE_DIR / "data/indisponiveis.json").read_text(encoding="utf-8")).get("ids", [])
    for pid in indisponiveis:
        assert pid not in html, f"Post indisponível ainda presente no HTML: {pid}"

    for expected in (
        "Natal-RN e Região",
        "Encontre o imóvel que atende às suas necessidades sob as melhores condições do mercado!",
        "<span>Localidades</span>",
        "Corretora Imobiliária - CRECI 7782-F",
        "teresa-perfil.webp",
        "teresa-caricatura.webp",
        "filtro-finalidade",
        "filtro-localidade",
        "filtro-preco",
        "filtro-metragem",
        "filtro-quartos",
        "filtro-vagas",
        "Parque das Nações",
        "© 2026",
    ):
        assert expected in html, f"Elemento esperado ausente no HTML: {expected}"

    for forbidden in (
        "Catálogo atualizado em",
        "Localidades atendidas",
        'class="brand-creci"',
        'value="Av. Ayrton Senna"',
        'value="YBY Natureza"',
        'value="Condomínio YBY Natureza"',
        'value="Vila Park"',
    ):
        assert forbidden not in html, f"Elemento proibido ainda presente no HTML: {forbidden}"

    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
    emb = json.loads(re.search(r'<script id="imoveis-data" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert len(emb) == ld["@graph"][1]["numberOfItems"], "Divergência entre JSON-LD e catálogo embutido"

    missing = [
        src
        for src in re.findall(r'(?:src|poster)="(assets/[^"]+)"', html)
        if not (BASE_DIR / src).exists()
    ]
    assert not missing, f"Assets ausentes: {missing}"

    count = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(BASE_DIR.rglob("*")):
            rel = path.relative_to(BASE_DIR)
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if path.is_file() and path.name not in EXCLUDE_FILES and path.suffix.lower() != ".zip":
                zf.write(path, arcname=str(Path("teresacorretora-site") / rel))
                count += 1

    print(f"[OK] Validacao 100% aprovada! Imoveis ativos: {len(emb)} | Assets ausentes: 0")
    print(f"[OK] ZIP gerado: {OUT_ZIP} ({count} arquivos, {OUT_ZIP.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
