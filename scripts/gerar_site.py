#!/usr/bin/env python3
"""
Etapa 3 — Geração Estática Pré-Renderizada (SSG) e SEO Técnico.

Lê data/imoveis.json (respeitando data/indisponiveis.json), pré-renderiza todos
os cards diretamente no index.html usando Jinja2 (templates/index_template.html),
injeta metadados Open Graph, Twitter Cards, Canonical e Schema.org
(RealEstateAgent + ItemList/RealEstateListing), e gera sitemap.xml e robots.txt.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from dotenv import load_dotenv
from jinja2 import Environment, FileSystemLoader, select_autoescape

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = BASE_DIR / "data" / "imoveis.json"
INDISPONIVEIS_PATH = BASE_DIR / "data" / "indisponiveis.json"
TEMPLATES_DIR = BASE_DIR / "templates"


def limpar_whatsapp(numero: str) -> str:
    digitos = re.sub(r"\D+", "", numero or "")
    if digitos and not digitos.startswith("55") and len(digitos) in (10, 11):
        digitos = "55" + digitos
    return digitos


def formatar_telefone_exibicao(digitos: str) -> str:
    if len(digitos) == 13 and digitos.startswith("55"):
        return f"+55 ({digitos[2:4]}) {digitos[4:9]}-{digitos[9:]}"
    if len(digitos) == 12 and digitos.startswith("55"):
        return f"+55 ({digitos[2:4]}) {digitos[4:8]}-{digitos[8:]}"
    return digitos


def montar_url_absoluta(base_url: str, rel_path: str) -> str:
    base = base_url.rstrip("/")
    rel = rel_path.lstrip("/")
    return f"{base}/{rel}" if rel else f"{base}/"


def extrair_primeiro_inteiro(texto: Optional[str]) -> Optional[int]:
    if not texto:
        return None
    m = re.search(r"\d+", str(texto))
    return int(m.group(0)) if m else None


def extrair_metragem_numerica(texto: Optional[str]) -> Optional[float]:
    if not texto:
        return None
    matches = re.findall(r"\d+(?:[.,]\d+)?", str(texto))
    if not matches:
        return None
    valores: list[float] = []
    for raw in matches:
        try:
            valores.append(float(raw.replace(",", ".")))
        except ValueError:
            pass
    return max(valores) if valores else None


def normalizar_localidade(im: dict[str, Any]) -> str:
    bairro = (im.get("bairro") or "").strip()
    contexto = f"{im.get('titulo', '')} {im.get('descricao_limpa', '')} {bairro}".lower()
    if "yby natureza" in contexto:
        return "Parque das Nações"
    if "veredas" in contexto or bairro.lower() in {"av. ayrton senna", "vila park"}:
        return "Ponta Negra"
    if not bairro or bairro.lower() in {"não informado", "nao informado", "indefinido"}:
        return "Natal-RN e Região"
    return bairro


def detectar_finalidades(im: dict[str, Any]) -> list[str]:
    existentes = im.get("finalidades")
    if isinstance(existentes, list) and existentes:
        return existentes

    preco_txt = (im.get("preco") or "").lower()
    desc_txt = (im.get("descricao_limpa") or "").lower()
    preco_num = im.get("preco_numerico")

    eh_aluguel = (
        "/mês" in preco_txt
        or "/mes" in preco_txt
        or "locação" in preco_txt
        or "aluguel" in preco_txt
        or "para locação" in desc_txt
        or "disponível para locação" in desc_txt
        or "valor da locação" in desc_txt
        or (preco_num is not None and float(preco_num) < 15000)
    )
    eh_venda = (
        "locação e venda" in desc_txt
        or "venda e locação" in desc_txt
        or not eh_aluguel
    )

    finalidades: list[str] = []
    if eh_venda:
        finalidades.append("Venda")
    if eh_aluguel:
        finalidades.append("Aluguel")
    return finalidades or ["Venda"]


def detectar_operacao(im: dict[str, Any]) -> str:
    fins = detectar_finalidades(im)
    if fins == ["Aluguel"]:
        return "locacao"
    return "venda"


def construir_json_ld(
    imoveis: list[dict[str, Any]],
    site_url: str,
    corretora_nome: str,
    corretora_creci: str,
    whatsapp_digits: str,
    instagram_perfil: str,
    cidade_padrao: str,
    og_image_url: str,
) -> dict[str, Any]:
    site_canonical = site_url.rstrip("/") + "/"
    agent_id = f"{site_canonical}#corretora"

    agent_node: dict[str, Any] = {
        "@type": "RealEstateAgent",
        "@id": agent_id,
        "name": corretora_nome,
        "description": (
            f"{corretora_nome} ({corretora_creci}) — Corretora de imóveis em "
            f"{cidade_padrao}. Apartamentos, casas, terrenos e lançamentos."
        ),
        "url": site_canonical,
        "areaServed": {
            "@type": "AdministrativeArea",
            "name": cidade_padrao,
            "address": {
                "@type": "PostalAddress",
                "addressLocality": "Natal",
                "addressRegion": "RN",
                "addressCountry": "BR",
            },
        },
        "address": {
            "@type": "PostalAddress",
            "addressLocality": "Natal",
            "addressRegion": "RN",
            "addressCountry": "BR",
        },
        "identifier": corretora_creci,
        "sameAs": [f"https://www.instagram.com/{instagram_perfil}/"],
    }
    if whatsapp_digits:
        agent_node["telephone"] = f"+{whatsapp_digits}"
    if og_image_url:
        agent_node["image"] = og_image_url

    item_list_elements: list[dict[str, Any]] = []
    for pos, im in enumerate(imoveis, start=1):
        img_url = ""
        if im.get("imagem_capa") and im["imagem_capa"].get("src"):
            img_url = montar_url_absoluta(site_url, im["imagem_capa"]["src"])

        listing: dict[str, Any] = {
            "@type": "RealEstateListing",
            "name": im.get("titulo", f"Imóvel em {cidade_padrao}"),
            "description": im.get("descricao_limpa") or im.get("alt_text_seo") or "",
            "url": f"{site_canonical}#imovel-{im['id']}",
            "datePosted": im.get("data_publicacao") or datetime.now(timezone.utc).date().isoformat(),
            "address": {
                "@type": "PostalAddress",
                "streetAddress": im.get("bairro") or "Natal-RN e Região",
                "addressLocality": (im.get("cidade") or "Natal").split("-")[0].strip(),
                "addressRegion": "RN",
                "addressCountry": "BR",
            },
            "broker": {"@id": agent_id},
        }
        if img_url:
            listing["image"] = img_url

        if im.get("preco_numerico") is not None:
            listing["offers"] = {
                "@type": "Offer",
                "price": im["preco_numerico"],
                "priceCurrency": "BRL",
                "availability": "https://schema.org/InStock",
                "url": f"{site_canonical}#imovel-{im['id']}",
            }

        item_list_elements.append(
            {
                "@type": "ListItem",
                "position": pos,
                "item": listing,
            }
        )

    item_list_node = {
        "@type": "ItemList",
        "@id": f"{site_canonical}#catalogo-imoveis",
        "name": f"Imóveis disponíveis em {cidade_padrao} — {corretora_nome}",
        "numberOfItems": len(item_list_elements),
        "itemListElement": item_list_elements,
    }

    return {
        "@context": "https://schema.org",
        "@graph": [agent_node, item_list_node],
    }


def gerar_sitemap(site_url: str, lastmod: str) -> str:
    canonical = site_url.rstrip("/") + "/"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{canonical}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>daily</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )


def gerar_robots(site_url: str) -> str:
    sitemap_url = montar_url_absoluta(site_url, "sitemap.xml")
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /raw_ig/\n"
        "Disallow: /scripts/\n"
        "Disallow: /templates/\n\n"
        f"Sitemap: {sitemap_url}\n"
    )


def main() -> int:
    load_dotenv(BASE_DIR / ".env")

    parser = argparse.ArgumentParser(
        description="Gera index.html pré-renderizado, sitemap.xml e robots.txt."
    )
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument(
        "--base-url",
        default=os.getenv("SITE_BASE_URL", "https://teresa-corretora-creci7782.github.io"),
    )
    parser.add_argument(
        "--nome",
        default=os.getenv("CORRETORA_NOME", "Teresa Gomes"),
    )
    parser.add_argument(
        "--creci",
        default=os.getenv("CORRETORA_CRECI", "CRECI 7782-F · 17ª Região RN"),
    )
    parser.add_argument(
        "--whatsapp",
        default=os.getenv("CORRETORA_WHATSAPP", "5584996920111"),
    )
    parser.add_argument(
        "--perfil",
        default=os.getenv("INSTAGRAM_PERFIL", "teresacorretora_creci7782").lstrip("@"),
    )
    parser.add_argument(
        "--cidade",
        default=os.getenv("CORRETORA_CIDADE", "Natal-RN e Região"),
    )
    args = parser.parse_args()

    if not args.data.exists():
        print(f"[ERRO] Catálogo não encontrado em {args.data}. Execute a Etapa 2 primeiro.")
        return 1

    catalogo = json.loads(args.data.read_text(encoding="utf-8"))
    ids_indisponiveis: set[str] = set()
    if INDISPONIVEIS_PATH.exists():
        ids_indisponiveis = set(
            json.loads(INDISPONIVEIS_PATH.read_text(encoding="utf-8")).get("ids", [])
        )

    imoveis: list[dict[str, Any]] = [
        im for im in catalogo.get("imoveis", []) if im.get("id") not in ids_indisponiveis
    ]

    site_url = args.base_url.rstrip("/")
    site_canonical = site_url + "/"
    whatsapp_digits = limpar_whatsapp(args.whatsapp)
    whatsapp_display = formatar_telefone_exibicao(whatsapp_digits)
    whatsapp_msg_geral = quote(
        f"Olá {args.nome}! Vim pelo seu catálogo de imóveis em {args.cidade} e gostaria de atendimento."
    )
    whatsapp_url_geral = (
        f"https://wa.me/{whatsapp_digits}?text={whatsapp_msg_geral}"
        if whatsapp_digits
        else f"https://www.instagram.com/{args.perfil}/"
    )

    tipos_set: set[str] = set()
    localidades_set: set[str] = set()

    # Prepara atributos de busca, filtros numéricos e links diretos de WhatsApp em cada imóvel
    for im in imoveis:
        tags_tipo = im.get("tags_tipo")
        if not tags_tipo:
            subtipo = im.get("subtipo")
            tags_tipo = (
                [im["tipo"], subtipo]
                if subtipo and subtipo != im.get("tipo")
                else [im.get("tipo", "Outros")]
            )
        im["tags_tipo"] = tags_tipo
        for t in tags_tipo:
            if t:
                tipos_set.add(t)

        localidade = normalizar_localidade(im)
        im["bairro"] = localidade
        im["localidade"] = localidade
        localidades_set.add(localidade)

        finalidades = detectar_finalidades(im)
        im["finalidades"] = finalidades
        im["operacao"] = detectar_operacao(im)
        im["preco_numerico_attr"] = (
            "" if im.get("preco_numerico") is None else f"{float(im['preco_numerico']):.2f}"
        )
        m2_num = extrair_metragem_numerica(im.get("metragem"))
        im["metragem_numerico_attr"] = "" if m2_num is None else f"{m2_num:.2f}"
        q_num = extrair_primeiro_inteiro(im.get("quartos"))
        im["quartos_numerico_attr"] = "" if q_num is None else str(q_num)
        v_num = extrair_primeiro_inteiro(im.get("vagas"))
        im["vagas_numerico_attr"] = "" if v_num is None else str(v_num)

        partes_busca = [
            im.get("titulo", ""),
            " ".join(tags_tipo),
            " ".join(finalidades),
            localidade,
            im.get("cidade", ""),
            im.get("preco", ""),
            im.get("quartos") or "",
            im.get("vagas") or "",
            im.get("metragem") or "",
            im.get("descricao_limpa", ""),
        ]
        im["texto_busca"] = " ".join(p for p in partes_busca if p).lower()

        msg_imovel = quote(
            f"Olá {args.nome}! Tenho interesse no imóvel: {im.get('titulo')} "
            f"({localidade}, {im.get('preco')}). Poderia me passar mais detalhes?"
        )
        im["whatsapp_url"] = (
            f"https://wa.me/{whatsapp_digits}?text={msg_imovel}"
            if whatsapp_digits
            else im.get("url_instagram", f"https://www.instagram.com/{args.perfil}/")
        )

    tipos_unicos = sorted(tipos_set)
    localidades_unicas = sorted(localidades_set)

    og_image_rel = ""
    for im in imoveis:
        if im.get("imagem_capa") and im["imagem_capa"].get("src"):
            og_image_rel = im["imagem_capa"]["src"]
            break
    og_image_url = montar_url_absoluta(site_url, og_image_rel) if og_image_rel else ""

    meta_title = f"{args.nome} ({args.creci}) | Imóveis em {args.cidade}"
    localidades_amostra = ", ".join(localidades_unicas[:5])
    meta_description = (
        f"Encontre apartamentos, casas, terrenos e lançamentos em {args.cidade}"
        + (f" ({localidades_amostra} e arredores)" if localidades_amostra else "")
        + f" com {args.nome} ({args.creci}). Atendimento direto pelo WhatsApp."
    )

    json_ld = construir_json_ld(
        imoveis=imoveis,
        site_url=site_url,
        corretora_nome=args.nome,
        corretora_creci=args.creci,
        whatsapp_digits=whatsapp_digits,
        instagram_perfil=args.perfil,
        cidade_padrao=args.cidade,
        og_image_url=og_image_url,
    )

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("index_template.html")

    agora = datetime.now(timezone.utc)
    lastmod = agora.date().isoformat()

    html = template.render(
        meta_title=meta_title,
        meta_description=meta_description,
        site_url=site_url,
        site_canonical=site_canonical,
        og_image_url=og_image_url,
        corretora_nome=args.nome,
        corretora_creci=args.creci,
        corretora_cidade=args.cidade,
        instagram_perfil=args.perfil,
        whatsapp_digits=whatsapp_digits,
        whatsapp_display=whatsapp_display,
        whatsapp_url_geral=whatsapp_url_geral,
        imoveis=imoveis,
        tipos=tipos_unicos,
        localidades=localidades_unicas,
        json_ld_str=json.dumps(json_ld, ensure_ascii=False, indent=2).replace("</", "<\\/"),
        imoveis_json_str=json.dumps(imoveis, ensure_ascii=False).replace("</", "<\\/"),
        ano_atual=agora.year,
    )

    # Persiste localidades e finalidades normalizadas em data/imoveis.json
    catalogo["imoveis"] = imoveis
    args.data.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2), encoding="utf-8")

    (BASE_DIR / "index.html").write_text(html, encoding="utf-8")
    (BASE_DIR / "sitemap.xml").write_text(gerar_sitemap(site_url, lastmod), encoding="utf-8")
    (BASE_DIR / "robots.txt").write_text(gerar_robots(site_url), encoding="utf-8")
    (BASE_DIR / ".nojekyll").write_text("", encoding="utf-8")

    print(
        f"[OK] Etapa 3 concluída!\n"
        f"  - index.html ({len(imoveis)} imóveis pré-renderizados, {len(localidades_unicas)} localidades)\n"
        f"  - sitemap.xml (lastmod={lastmod}, canonical={site_canonical})\n"
        f"  - robots.txt\n"
        f"  - .nojekyll"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
