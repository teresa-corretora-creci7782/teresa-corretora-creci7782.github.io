#!/usr/bin/env python3
"""
Etapa 1 — Coleta de Mídia e Metadados do Instagram.

Baixa os posts mais recentes de um perfil público do Instagram (legendas .txt,
imagens de carrosséis .jpg e vídeos/Reels .mp4) na pasta raw_ig/.
Caso o instaloader sofra bloqueio anônimo, tenta fallback com yt-dlp ou orienta
o uso do subagente de navegador.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import instaloader
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "raw_ig"


def coletar_com_instaloader(perfil: str, limite: int, raw_dir: Path) -> list[dict[str, Any]]:
    """Coleta posts públicos usando instaloader de forma anônima."""
    raw_dir.mkdir(parents=True, exist_ok=True)

    loader = instaloader.Instaloader(
        download_pictures=True,
        download_videos=True,
        download_video_thumbnails=True,
        download_geotags=False,
        download_comments=False,
        save_metadata=True,
        compress_json=False,
        post_metadata_txt_pattern="{caption}",
        filename_pattern="{date_utc:%Y-%m-%d_%H-%M-%S}_{shortcode}",
        max_connection_attempts=2,
        request_timeout=30.0,
    )

    print(f"[instaloader] Carregando perfil público @{perfil}...")
    profile = instaloader.Profile.from_username(loader.context, perfil)
    def _safe_prop(obj: Any, attr: str, default: Any = None) -> Any:
        try:
            return getattr(obj, attr)
        except Exception:
            return default

    print(
        f"[instaloader] Perfil encontrado: {_safe_prop(profile, 'full_name', perfil)} "
        f"(@{profile.username}) | Posts públicos: {_safe_prop(profile, 'mediacount')}"
    )

    perfil_info = {
        "username": profile.username,
        "full_name": _safe_prop(profile, "full_name"),
        "biography": _safe_prop(profile, "biography"),
        "external_url": _safe_prop(profile, "external_url"),
        "followers": _safe_prop(profile, "followers"),
        "mediacount": _safe_prop(profile, "mediacount"),
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }
    (raw_dir / "perfil.json").write_text(
        json.dumps(perfil_info, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    posts_coletados: list[dict[str, Any]] = []

    for idx, post in enumerate(profile.get_posts(), start=1):
        if idx > limite:
            break

        post_dir = raw_dir / post.shortcode
        post_dir.mkdir(parents=True, exist_ok=True)
        print(f"[instaloader] ({idx}/{limite}) Baixando post {post.shortcode} ({post.date_utc:%Y-%m-%d})...")

        try:
            # Redireciona o download para a pasta do post
            loader.dirname_pattern = str(post_dir)
            loader.download_post(post, target=post.shortcode)
        except Exception as exc:
            print(f"  [aviso] Erro ao baixar mídia de {post.shortcode}: {exc}")

        # Garante que a legenda exista em .txt mesmo se vazia
        txt_files = sorted(post_dir.glob("*.txt"))
        caption = post.caption or ""
        if not txt_files:
            (post_dir / f"{post.shortcode}.txt").write_text(caption, encoding="utf-8")

        imagens = sorted(
            p.name
            for p in post_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
        videos = sorted(p.name for p in post_dir.glob("*.mp4"))

        post_meta = {
            "shortcode": post.shortcode,
            "url": f"https://www.instagram.com/p/{post.shortcode}/",
            "date_utc": post.date_utc.replace(tzinfo=timezone.utc).isoformat(),
            "typename": post.typename,
            "is_video": post.is_video,
            "caption": caption,
            "likes": post.likes,
            "images": imagens,
            "videos": videos,
            "folder": post.shortcode,
            "source": "instaloader",
        }
        (post_dir / "meta.json").write_text(
            json.dumps(post_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        posts_coletados.append(post_meta)

        # Pausa gentil para reduzir risco de rate-limit
        time.sleep(1.2)

    return posts_coletados


def coletar_com_ytdlp(perfil: str, limite: int, raw_dir: Path) -> list[dict[str, Any]]:
    """Fallback usando yt-dlp caso instaloader sofra bloqueio anônimo."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    url = f"https://www.instagram.com/{perfil}/"
    print(f"[yt-dlp] Tentando fallback para {url} (limite: {limite})...")

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--playlist-end",
        str(limite),
        "--write-info-json",
        "--write-description",
        "--write-thumbnail",
        "--convert-thumbnails",
        "jpg",
        "--ignore-errors",
        "-o",
        str(raw_dir / "%(id)s" / "%(id)s.%(ext)s"),
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 and not any(raw_dir.iterdir()):
        raise RuntimeError(
            f"yt-dlp falhou (code={proc.returncode}):\n{proc.stderr.strip()}"
        )

    posts_coletados: list[dict[str, Any]] = []
    for post_dir in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        info_files = list(post_dir.glob("*.info.json"))
        info: dict[str, Any] = {}
        if info_files:
            info = json.loads(info_files[0].read_text(encoding="utf-8"))

        desc_files = list(post_dir.glob("*.description"))
        caption = info.get("description") or ""
        if not caption and desc_files:
            caption = desc_files[0].read_text(encoding="utf-8")

        (post_dir / f"{post_dir.name}.txt").write_text(caption, encoding="utf-8")

        imagens = sorted(
            p.name
            for p in post_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
        videos = sorted(p.name for p in post_dir.glob("*.mp4"))
        post_meta = {
            "shortcode": post_dir.name,
            "url": info.get("webpage_url") or f"https://www.instagram.com/p/{post_dir.name}/",
            "date_utc": info.get("timestamp"),
            "typename": "GraphVideo" if videos else "GraphImage",
            "is_video": bool(videos),
            "caption": caption,
            "images": imagens,
            "videos": videos,
            "folder": post_dir.name,
            "source": "yt-dlp",
        }
        (post_dir / "meta.json").write_text(
            json.dumps(post_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        posts_coletados.append(post_meta)

    return posts_coletados


def salvar_manifesto(raw_dir: Path, perfil: str, posts: list[dict[str, Any]]) -> Path:
    manifesto = {
        "perfil": perfil,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "total_posts": len(posts),
        "posts": posts,
    }
    manifesto_path = raw_dir / "manifest.json"
    manifesto_path.write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifesto_path


def main() -> int:
    load_dotenv(BASE_DIR / ".env")

    parser = argparse.ArgumentParser(
        description="Coleta posts recentes de um perfil público do Instagram."
    )
    parser.add_argument(
        "--perfil",
        default=os.getenv("INSTAGRAM_PERFIL", "teresacorretora_creci7782").lstrip("@"),
        help="Nome de usuário do perfil público no Instagram (sem @).",
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=40,
        help="Número máximo de posts mais recentes a baixar (padrão: 40).",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=RAW_DIR,
        help="Diretório de saída para arquivos brutos (padrão: raw_ig/).",
    )
    args = parser.parse_args()

    posts: list[dict[str, Any]] = []
    erro_instaloader: Exception | None = None

    try:
        posts = coletar_com_instaloader(args.perfil, args.limite, args.saida)
    except Exception as exc:
        erro_instaloader = exc
        print(f"[instaloader] Bloqueio ou erro durante a coleta anônima: {exc}")

    if not posts:
        try:
            posts = coletar_com_ytdlp(args.perfil, args.limite, args.saida)
        except Exception as exc:
            print(f"[yt-dlp] Fallback também falhou: {exc}")
            if erro_instaloader:
                print(
                    "\n[BLOQUEIO] Tanto instaloader quanto yt-dlp foram bloqueados pelo Instagram.\n"
                    "Use o subagente de navegador como fallback para coletar o perfil público."
                )
            return 2

    manifesto_path = salvar_manifesto(args.saida, args.perfil, posts)
    total_imgs = sum(len(p["images"]) for p in posts)
    total_vids = sum(len(p["videos"]) for p in posts)
    print(
        f"\n[OK] Coleta concluída: {len(posts)} posts, {total_imgs} imagens e {total_vids} vídeos.\n"
        f"Manifesto salvo em: {manifesto_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
