#!/usr/bin/env python3
"""
Etapa 2 — Triagem Multimodal (Gemini 2.5 Flash) e Otimização de Mídia.

Lê os posts coletados em raw_ig/, envia legenda + até 4 imagens para o modelo
gemini-2.5-flash usando Structured Outputs (Pydantic), filtra anúncios reais de
imóveis, converte imagens para WebP (<=1200px, qualidade 82) com nomes amigáveis
para SEO, comprime vídeos via ffmpeg (720p) e gera data/imoveis.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "raw_ig"
ASSETS_IMOVEIS_DIR = BASE_DIR / "assets" / "imoveis"
DATA_DIR = BASE_DIR / "data"
CACHE_PATH = RAW_DIR / "gemini_cache.json"

TipoImovel = Literal[
    "Apartamento",
    "Casa",
    "Terreno",
    "Comercial",
    "Lançamento",
    "Outros",
]


class AnaliseImovel(BaseModel):
    eh_anuncio_imovel: bool = Field(
        description=(
            "True apenas se o post anunciar a venda, locação ou lançamento de um "
            "imóvel específico (apartamento, casa, terreno, sala comercial, etc.). "
            "False para posts institucionais, dicas genéricas, feriados, frases "
            "motivacionais ou mensagens pessoais."
        )
    )
    motivo_descarte: Optional[str] = Field(
        default=None,
        description="Se eh_anuncio_imovel for False, breve justificativa do descarte.",
    )
    titulo: str = Field(
        default="",
        description="Título comercial claro e objetivo do imóvel (ex: 'Apartamento 3 Quartos em Capim Macio').",
    )
    tipo: TipoImovel = Field(
        default="Outros",
        description="Categoria principal do imóvel: Apartamento, Casa, Terreno, Comercial, Lançamento ou Outros.",
    )
    subtipo: Optional[Literal["Apartamento", "Casa", "Terreno", "Comercial"]] = Field(
        default=None,
        description=(
            "Obrigatório quando tipo == 'Lançamento': informe se o lançamento é "
            "Apartamento, Casa, Terreno ou Comercial. Caso contrário, null."
        ),
    )
    bairro: str = Field(
        default="",
        description="Bairro ou região onde o imóvel está localizado (ex: 'Capim Macio', 'Ponta Negra', 'Tirol').",
    )
    cidade: str = Field(
        default="Natal - RN",
        description="Cidade e estado do imóvel. Padrão: 'Natal - RN' quando não especificado outro município.",
    )
    preco: str = Field(
        default="Sob consulta",
        description="Preço formatado para exibição (ex: 'R$ 480.000', 'R$ 2.500/mês' ou 'Sob consulta').",
    )
    preco_numerico: Optional[float] = Field(
        default=None,
        description="Valor numérico em reais (float) se informado claramente, caso contrário null.",
    )
    quartos: Optional[str] = Field(
        default=None,
        description="Quantidade de quartos/suítes de forma concisa (ex: '3 quartos (1 suíte)', '2 quartos').",
    )
    vagas: Optional[str] = Field(
        default=None,
        description="Quantidade de vagas de garagem (ex: '2 vagas', '1 vaga').",
    )
    metragem: Optional[str] = Field(
        default=None,
        description="Área privativa ou total (ex: '85 m²', '240 m²').",
    )
    descricao_limpa: str = Field(
        default="",
        description=(
            "Descrição bem escrita, organizada em português natural, sem excesso de "
            "hashtags ou emojis poluídos, preservando os diferenciais reais do imóvel."
        ),
    )
    alt_text_seo: str = Field(
        default="",
        description=(
            "Texto alternativo (alt text) descritivo para Google Imagens baseado na "
            "foto principal, contendo tipo do imóvel, bairro e cidade (ex: "
            "'Sala ampla com varanda em apartamento à venda em Capim Macio, Natal - RN')."
        ),
    )


PROMPT_SISTEMA = """
Você é um especialista em mercado imobiliário brasileiro e SEO local em Natal - RN.
Analise a legenda do Instagram e as imagens fornecidas de um post do perfil de uma corretora de imóveis.

Regras obrigatórias:
1. Classifique `eh_anuncio_imovel` como True APENAS se o post anunciar um imóvel específico (venda, aluguel ou lançamento imobiliário). Descarte (False) posts institucionais, datas comemorativas, dicas genéricas de financiamento/decoração, depoimentos sem imóvel específico ou mensagens pessoais.
2. Combine informações da legenda COM textos, selos, preços, plantas e ícones desenhados nas imagens (frequentemente preço, metragem, bairro, número de quartos ou vagas aparecem apenas na arte da imagem).
3. Se o post for anúncio de imóvel:
   - `cidade`: use "Natal - RN" como padrão, salvo se o post citar claramente outra cidade (ex: "Parnamirim - RN", "Pipa - RN", "São Gonçalo do Amarante - RN").
   - `preco_numerico`: extraia o valor numérico em reais como float (ex: 450000.0). Se houver "a partir de R$ 350 mil", use 350000.0 e `preco` = "A partir de R$ 350.000". Se não houver valor, use `preco` = "Sob consulta" e `preco_numerico` = null.
   - `descricao_limpa`: remova blocos de hashtags, menções desnecessárias e excesso de emojis, mantendo informações úteis (localização, condomínio, lazer, diferenciais, condição de pagamento).
   - `alt_text_seo`: descreva o que aparece visualmente na primeira foto integrando tipo do imóvel, bairro e cidade de forma natural (máx. 150 caracteres).
""".strip()


def slugify(texto: str) -> str:
    normalizado = unicodedata.normalize("NFKD", texto or "")
    ascii_str = normalizado.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    return slug or "imovel"


def carregar_posts_brutos(raw_dir: Path) -> list[dict[str, Any]]:
    manifesto_path = raw_dir / "manifest.json"
    if manifesto_path.exists():
        data = json.loads(manifesto_path.read_text(encoding="utf-8"))
        return data.get("posts", [])

    # Fallback: varrer subpastas de raw_ig/
    posts: list[dict[str, Any]] = []
    for post_dir in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        meta_path = post_dir / "meta.json"
        if meta_path.exists():
            posts.append(json.loads(meta_path.read_text(encoding="utf-8")))
            continue
        txts = sorted(post_dir.glob("*.txt"))
        caption = txts[0].read_text(encoding="utf-8") if txts else ""
        posts.append(
            {
                "shortcode": post_dir.name,
                "url": f"https://www.instagram.com/p/{post_dir.name}/",
                "date_utc": None,
                "caption": caption,
                "images": sorted(p.name for p in post_dir.glob("*.jpg")),
                "videos": sorted(p.name for p in post_dir.glob("*.mp4")),
                "folder": post_dir.name,
            }
        )
    return posts


def preparar_imagem_para_gemini(img_path: Path, max_dim: int = 1024) -> types.Part:
    """Redimensiona temporariamente em memória para envio eficiente à API Gemini."""
    from io import BytesIO

    with Image.open(img_path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")


MODELOS_FALLBACK = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
]


def analisar_post_gemini(
    client: genai.Client,
    caption: str,
    image_paths: list[Path],
    modelo: str = "gemini-3.5-flash-lite",
) -> AnaliseImovel:
    conteudos: list[Any] = [
        f"Legenda do post no Instagram:\n\n{caption or '(Sem legenda)'}\n\n"
        f"Analise a legenda e as {len(image_paths)} imagem(ns) anexadas e retorne o JSON estruturado."
    ]
    for img_path in image_paths[:4]:
        conteudos.append(preparar_imagem_para_gemini(img_path))

    candidatos = [modelo] + [m for m in MODELOS_FALLBACK if m != modelo]
    ultimo_erro: Exception | None = None

    for modelo_atual in candidatos:
        for tentativa in range(1, 4):
            try:
                resp = client.models.generate_content(
                    model=modelo_atual,
                    contents=conteudos,
                    config=types.GenerateContentConfig(
                        system_instruction=PROMPT_SISTEMA,
                        response_mime_type="application/json",
                        response_schema=AnaliseImovel,
                        temperature=0.1,
                    ),
                )
                if resp.parsed is not None:
                    return resp.parsed
                return AnaliseImovel.model_validate_json(resp.text)
            except Exception as exc:
                ultimo_erro = exc
                msg = str(exc)
                # Se atingiu cota diária (429 PerDay) ou modelo indisponível (404), troca imediatamente de modelo
                if "404" in msg or "PerDay" in msg or "RESOURCE_EXHAUSTED" in msg:
                    print(f"  [fallback] Modelo {modelo_atual} indisponível/cota excedida; tentando próximo modelo...")
                    break
                if tentativa < 3:
                    espera = 2 ** tentativa
                    print(f"  [retry {tentativa}/3] Erro {modelo_atual} ({exc}); aguardando {espera}s...")
                    time.sleep(espera)

    raise RuntimeError(f"Todos os modelos Gemini falharam. Último erro: {ultimo_erro}")


def converter_para_webp(
    src_path: Path, dst_path: Path, max_width: int = 1200, quality: int = 82
) -> tuple[int, int]:
    """Converte imagem para WebP com largura máxima e retorna (width, height)."""
    with Image.open(src_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        if img.width > max_width:
            new_height = max(1, round(img.height * (max_width / img.width)))
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(dst_path, format="WEBP", quality=quality, method=6)
        return img.width, img.height


def encontrar_ffmpeg() -> Optional[str]:
    bin_path = shutil.which("ffmpeg")
    if bin_path:
        return bin_path
    local_app = os.getenv("LOCALAPPDATA")
    if local_app:
        winget_root = Path(local_app) / "Microsoft" / "WinGet"
        if winget_root.exists():
            for match in winget_root.rglob("ffmpeg.exe"):
                return str(match)
    return None


def comprimir_video_ffmpeg(src_path: Path, dst_path: Path) -> bool:
    """Comprime vídeo para 720p H.264/AAC leve para GitHub Pages."""
    ffmpeg_bin = encontrar_ffmpeg()
    if not ffmpeg_bin:
        print("  [aviso] ffmpeg não encontrado no PATH; copiando vídeo sem recomprimir.")
        shutil.copy2(src_path, dst_path)
        return True

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(src_path),
        "-vf",
        "scale='if(gt(iw,ih),min(1280,iw),-2)':'if(gt(iw,ih),-2,min(1280,ih))'",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "28",
        "-maxrate",
        "1800k",
        "-bufsize",
        "3600k",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        str(dst_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"  [aviso] Falha ao comprimir {src_path.name} via ffmpeg: {proc.stderr[-300:]}")
        return False
    return True


def main() -> int:
    load_dotenv(BASE_DIR / ".env")

    parser = argparse.ArgumentParser(
        description="Triagem multimodal com Gemini 2.5 Flash e otimização de mídia."
    )
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument(
        "--modelo",
        default=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        help="Modelo Gemini multimodal (padrão: gemini-3.5-flash-lite; fallback automático se indisponível).",
    )
    parser.add_argument(
        "--reprocessar",
        action="store_true",
        help="Ignora o cache local e reenvia todos os posts para o Gemini.",
    )
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print(
            "[ERRO] Variável GEMINI_API_KEY não encontrada.\n"
            "Configure GEMINI_API_KEY no arquivo .env ou nas variáveis de ambiente."
        )
        return 1

    posts = carregar_posts_brutos(args.raw_dir)
    if not posts:
        print(f"[ERRO] Nenhum post encontrado em {args.raw_dir}. Execute a Etapa 1 primeiro.")
        return 1

    cache: dict[str, Any] = {}
    if CACHE_PATH.exists() and not args.reprocessar:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))

    indisponiveis_path = DATA_DIR / "indisponiveis.json"
    ids_indisponiveis: set[str] = set()
    if indisponiveis_path.exists():
        ids_indisponiveis = set(
            json.loads(indisponiveis_path.read_text(encoding="utf-8")).get("ids", [])
        )

    saida_json = DATA_DIR / "imoveis.json"
    existentes_por_id: dict[str, dict[str, Any]] = {}
    existentes_ordem: list[str] = []
    if saida_json.exists() and not args.reprocessar:
        dados_existentes = json.loads(saida_json.read_text(encoding="utf-8"))
        for item in dados_existentes.get("imoveis", []):
            if item.get("id") and item["id"] not in ids_indisponiveis:
                existentes_por_id[item["id"]] = item
                existentes_ordem.append(item["id"])

    client = genai.Client(api_key=api_key)
    novos_aprovados: list[dict[str, Any]] = []
    descartados = 0

    for idx, post in enumerate(posts, start=1):
        shortcode = post["shortcode"]
        if shortcode in ids_indisponiveis:
            descartados += 1
            print(f"[{idx}/{len(posts)}] Pulando post indisponível {shortcode} (data/indisponiveis.json).")
            continue
        if shortcode in existentes_por_id and not args.reprocessar:
            print(f"[{idx}/{len(posts)}] Já catalogado: {shortcode} ({existentes_por_id[shortcode].get('titulo', '')}) — mantido.")
            continue
        post_dir = args.raw_dir / post.get("folder", shortcode)
        caption = post.get("caption", "")

        image_paths = [
            post_dir / name
            for name in post.get("images", [])
            if (post_dir / name).exists()
        ]
        if not image_paths:
            image_paths = sorted(
                p
                for p in post_dir.iterdir()
                if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
            )

        video_paths = [
            post_dir / name
            for name in post.get("videos", [])
            if (post_dir / name).exists()
        ]
        if not video_paths:
            video_paths = sorted(post_dir.glob("*.mp4"))

        print(
            f"[{idx}/{len(posts)}] Analisando post {shortcode} "
            f"({len(image_paths)} img, {len(video_paths)} vid)..."
        )

        if shortcode in cache and not args.reprocessar:
            analise = AnaliseImovel.model_validate(cache[shortcode])
            print("  (cache reutilizado)")
        else:
            analise = analisar_post_gemini(client, caption, image_paths, modelo=args.modelo)
            cache[shortcode] = analise.model_dump()
            CACHE_PATH.write_text(
                json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            time.sleep(0.5)

        if not analise.eh_anuncio_imovel:
            descartados += 1
            print(f"  -> DESCARTADO: {analise.motivo_descarte or 'Não é anúncio de imóvel'}")
            continue

        # Normaliza bairro ausente ou genérico
        bairro_limpo = (analise.bairro or "").strip()
        if not bairro_limpo or bairro_limpo.lower() in {"não informado", "nao informado", "indefinido", "n/a", "null"}:
            bairro_limpo = "Natal"

        # Slug amigável para SEO (ex: apartamento-capim-macio)
        base_slug = slugify(f"{analise.tipo} {bairro_limpo if bairro_limpo != 'Natal' else analise.titulo}")
        out_dir = ASSETS_IMOVEIS_DIR / shortcode
        out_dir.mkdir(parents=True, exist_ok=True)

        imagens_otimizadas: list[dict[str, Any]] = []
        for i, img_path in enumerate(image_paths, start=1):
            filename = f"{base_slug}-{i:02d}.webp"
            dst = out_dir / filename
            if dst.exists() and not args.reprocessar:
                with Image.open(dst) as existing_img:
                    w, h = existing_img.size
            else:
                w, h = converter_para_webp(img_path, dst, max_width=1200, quality=82)
            rel_path = f"assets/imoveis/{shortcode}/{filename}"
            alt_text = (
                analise.alt_text_seo
                if i == 1 and analise.alt_text_seo
                else f"{analise.titulo} em {bairro_limpo or analise.cidade} - Foto {i}"
            )
            imagens_otimizadas.append(
                {
                    "src": rel_path,
                    "width": w,
                    "height": h,
                    "alt": alt_text,
                }
            )

        videos_otimizados: list[dict[str, Any]] = []
        for i, vid_path in enumerate(video_paths, start=1):
            filename = f"{base_slug}-video-{i:02d}.mp4"
            dst = out_dir / filename
            if (dst.exists() and dst.stat().st_size > 0 and not args.reprocessar) or comprimir_video_ffmpeg(vid_path, dst):
                videos_otimizados.append(
                    {
                        "src": f"assets/imoveis/{shortcode}/{filename}",
                        "poster": imagens_otimizadas[0]["src"] if imagens_otimizadas else "",
                    }
                )

        if not imagens_otimizadas and not videos_otimizados:
            descartados += 1
            print("  -> DESCARTADO: sem mídias válidas disponíveis.")
            continue

        subtipo_final = analise.subtipo if analise.tipo == "Lançamento" else None
        tags_tipo = (
            [analise.tipo, subtipo_final]
            if subtipo_final and subtipo_final != analise.tipo
            else [analise.tipo]
        )

        imovel_item = {
            "id": shortcode,
            "slug": f"{base_slug}-{shortcode.lower()}",
            "url_instagram": post.get("url") or f"https://www.instagram.com/p/{shortcode}/",
            "data_publicacao": post.get("date_utc"),
            "titulo": analise.titulo.strip() or f"{analise.tipo} em {bairro_limpo or analise.cidade}",
            "tipo": analise.tipo,
            "subtipo": subtipo_final,
            "tags_tipo": tags_tipo,
            "bairro": bairro_limpo,
            "cidade": analise.cidade.strip() or "Natal - RN",
            "preco": analise.preco.strip() or "Sob consulta",
            "preco_numerico": analise.preco_numerico,
            "quartos": analise.quartos,
            "vagas": analise.vagas,
            "metragem": analise.metragem,
            "descricao_limpa": analise.descricao_limpa.strip(),
            "alt_text_seo": analise.alt_text_seo.strip()
            or f"{analise.tipo} em {bairro_limpo}, {analise.cidade}",
            "imagem_capa": imagens_otimizadas[0] if imagens_otimizadas else None,
            "imagens": imagens_otimizadas,
            "videos": videos_otimizados,
            "tem_video": bool(videos_otimizados),
        }
        novos_aprovados.append(imovel_item)
        print(
            f"  -> NOVO IMÓVEL APROVADO: [{imovel_item['tipo']}] {imovel_item['titulo']} "
            f"| {imovel_item['bairro']} | {imovel_item['preco']}"
        )

    # Mescla novos imóveis no topo mantendo os existentes curados intactos
    ids_novos = {im["id"] for im in novos_aprovados}
    imoveis_finais = novos_aprovados + [
        existentes_por_id[eid] for eid in existentes_ordem if eid not in ids_novos
    ]

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    catalogo = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "total_analisados": len(posts),
        "total_aprovados": len(imoveis_finais),
        "total_novos": len(novos_aprovados),
        "total_descartados": descartados,
        "imoveis": imoveis_finais,
    }
    saida_json.write_text(
        json.dumps(catalogo, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n[OK] Etapa 2 concluída! {len(novos_aprovados)} novo(s) imóvel(is) adicionado(s), "
        f"{len(imoveis_finais)} no catálogo total, {descartados} descartados.\n"
        f"Catálogo salvo em: {saida_json}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
