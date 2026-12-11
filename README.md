# Catálogo Imobiliário Estático — @teresacorretora_creci7782

Pipeline completo em Python para transformar anúncios de imóveis do perfil público do Instagram `@teresacorretora_creci7782` em um site estático moderno, responsivo e otimizado para SEO local em **Natal-RN e Região**, pronto para hospedar no **GitHub Pages** (`https://teresa-corretora-creci7782.github.io/`).

## Estrutura do Projeto

- `scripts/coletar_ig.py` — **Etapa 1**: Coleta posts recentes do Instagram (legendas, carrosséis e vídeos/Reels) em `raw_ig/`.
- `scripts/processar_anuncios.py` — **Etapa 2**: Triagem multimodal via Gemini (Structured Outputs), otimização de imagens para WebP (`<=1200px`, qualidade 82) com slugs SEO, compressão de vídeos via `ffmpeg` (720p), marcação dupla de lançamentos (`Lançamento` + `Apartamento`/`Casa`/`Terreno`), filtro de `data/indisponiveis.json` e geração de `data/imoveis.json`.
- `scripts/gerar_site.py` — **Etapa 3**: Geração estática pré-renderizada (SSG) com Jinja2 (`templates/index_template.html`), Schema.org JSON-LD (`RealEstateAgent` + `ItemList`/`RealEstateListing`), Open Graph, Twitter Cards, `sitemap.xml` e `robots.txt`.
- `scripts/empacotar_zip.py` — Valida o site gerado e empacota uma versão limpa em `.zip` (sem `.env`, `raw_ig/` ou `.venv/`).
- `assets/css/style.css`, `assets/js/app.js` e `assets/img/` — Front-end responsivo com filtros instantâneos no DOM (Busca livre, Tipo de imóvel, Localidade, Preço, m², Quartos e Vagas) e modal com galeria de fotos + player de vídeo.

## Como Atualizar no Futuro

1. Certifique-se de ter `.env` preenchido a partir de `.env.example`.
2. Para ocultar algum imóvel vendido/alugado, adicione o shortcode dele em `data/indisponiveis.json`.
3. Execute as etapas em sequência:
   ```powershell
   .\.venv\Scripts\python.exe scripts\coletar_ig.py --perfil teresacorretora_creci7782 --limite 40
   .\.venv\Scripts\python.exe scripts\processar_anuncios.py
   .\.venv\Scripts\python.exe scripts\gerar_site.py
   ```
