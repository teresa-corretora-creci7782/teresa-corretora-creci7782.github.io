(() => {
  const dataEl = document.getElementById("imoveis-data");
  const imoveis = dataEl ? JSON.parse(dataEl.textContent || "[]") : [];
  const imoveisMap = new Map(imoveis.map((item) => [item.id, item]));

  const inputBusca = document.getElementById("filtro-busca");
  const multiSelects = Array.from(document.querySelectorAll(".multi-select"));
  const btnLimpar = document.getElementById("btn-limpar-filtros");
  const btnResetEmpty = document.getElementById("btn-reset-empty");
  const summaryEl = document.getElementById("results-summary");
  const emptyEl = document.getElementById("empty-state");
  const cards = Array.from(document.querySelectorAll(".property-card"));

  function normalizar(texto) {
    return (texto || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .trim();
  }

  function fecharMenus(exceto = null) {
    multiSelects.forEach((ms) => {
      if (ms === exceto) return;
      const trigger = ms.querySelector(".multi-select-trigger");
      const menu = ms.querySelector(".multi-select-menu");
      if (trigger) trigger.setAttribute("aria-expanded", "false");
      if (menu) menu.hidden = true;
    });
  }

  function atualizarRotuloMultiSelect(ms) {
    const placeholder = ms.dataset.placeholder || "Todos";
    const labelEl = ms.querySelector(".multi-select-label");
    const checked = Array.from(ms.querySelectorAll('input[type="checkbox"]:checked'));

    ms.classList.toggle("has-selection", checked.length > 0);
    if (!labelEl) return;

    if (checked.length === 0) {
      labelEl.textContent = placeholder;
    } else if (checked.length === 1) {
      labelEl.textContent = checked[0].nextElementSibling?.textContent || checked[0].value;
    } else {
      const primeiro = checked[0].nextElementSibling?.textContent || checked[0].value;
      labelEl.textContent = `${primeiro} +${checked.length - 1}`;
    }
  }

  function obterSelecionados(filterName) {
    const ms = multiSelects.find((el) => el.dataset.filter === filterName);
    if (!ms) return [];
    return Array.from(ms.querySelectorAll('input[type="checkbox"]:checked')).map((el) => el.value);
  }

  multiSelects.forEach((ms) => {
    const trigger = ms.querySelector(".multi-select-trigger");
    const menu = ms.querySelector(".multi-select-menu");

    trigger?.addEventListener("click", (e) => {
      e.stopPropagation();
      const abrindo = menu?.hidden;
      fecharMenus(ms);
      if (menu) menu.hidden = !abrindo;
      trigger.setAttribute("aria-expanded", abrindo ? "true" : "false");
    });

    menu?.addEventListener("click", (e) => e.stopPropagation());
    menu?.addEventListener("change", () => {
      atualizarRotuloMultiSelect(ms);
      aplicarFiltros();
    });
  });

  document.addEventListener("click", () => fecharMenus());

  function matchPreco(faixa, finalidades, operacao, precoStr) {
    const temPreco = precoStr !== "" && !Number.isNaN(Number(precoStr));
    const valor = temPreco ? Number(precoStr) : null;

    if (faixa === "sob-consulta") return valor === null;
    if (faixa === "locacao") return finalidades.includes("Aluguel") || operacao === "locacao";
    if (operacao === "locacao" || valor === null) return false;

    if (faixa === "venda-ate-250k") return valor <= 250000;
    if (faixa === "venda-250k-500k") return valor > 250000 && valor <= 500000;
    if (faixa === "venda-500k-1m") return valor > 500000 && valor <= 1000000;
    if (faixa === "venda-acima-1m") return valor > 1000000;
    return false;
  }

  function matchMetragem(faixa, m2Str) {
    if (m2Str === "" || Number.isNaN(Number(m2Str))) return false;
    const m2 = Number(m2Str);
    if (faixa === "ate-60") return m2 <= 60;
    if (faixa === "60-120") return m2 > 60 && m2 <= 120;
    if (faixa === "120-250") return m2 > 120 && m2 <= 250;
    if (faixa === "acima-250") return m2 > 250;
    return false;
  }

  function matchContagem(opcao, valStr) {
    if (valStr === "" || Number.isNaN(Number(valStr))) return false;
    const num = Number(valStr);
    if (opcao.endsWith("+")) {
      return num >= Number(opcao.slice(0, -1));
    }
    return num === Number(opcao);
  }

  function aplicarFiltros() {
    const termo = normalizar(inputBusca?.value);
    const selFinalidades = obterSelecionados("finalidade");
    const selTipos = obterSelecionados("tipo");
    const selLocalidades = obterSelecionados("localidade");
    const selPrecos = obterSelecionados("preco");
    const selMetragens = obterSelecionados("metragem");
    const selQuartos = obterSelecionados("quartos");
    const selVagas = obterSelecionados("vagas");

    let visiveis = 0;

    for (const card of cards) {
      const cardFinalidades = (card.dataset.finalidades || "Venda").split("|");
      const cardTipos = (card.dataset.tipos || card.dataset.tipo || "").split("|");
      const cardLocalidade = card.dataset.localidade || "";
      const cardOperacao = card.dataset.operacao || "venda";
      const cardPreco = card.dataset.preco || "";
      const cardMetragem = card.dataset.metragem || "";
      const cardQuartos = card.dataset.quartos || "";
      const cardVagas = card.dataset.vagas || "";
      const cardBusca = normalizar(card.dataset.busca || card.textContent);

      const okFinalidade =
        selFinalidades.length === 0 || selFinalidades.some((f) => cardFinalidades.includes(f));
      const okTipo = selTipos.length === 0 || selTipos.some((t) => cardTipos.includes(t));
      const okLocalidade =
        selLocalidades.length === 0 || selLocalidades.includes(cardLocalidade);
      const okPreco =
        selPrecos.length === 0 ||
        selPrecos.some((faixa) => matchPreco(faixa, cardFinalidades, cardOperacao, cardPreco));
      const okMetragem =
        selMetragens.length === 0 ||
        selMetragens.some((faixa) => matchMetragem(faixa, cardMetragem));
      const okQuartos =
        selQuartos.length === 0 || selQuartos.some((op) => matchContagem(op, cardQuartos));
      const okVagas =
        selVagas.length === 0 || selVagas.some((op) => matchContagem(op, cardVagas));
      const okBusca = !termo || cardBusca.includes(termo);

      const mostrar =
        okFinalidade &&
        okTipo &&
        okLocalidade &&
        okPreco &&
        okMetragem &&
        okQuartos &&
        okVagas &&
        okBusca;

      card.hidden = !mostrar;
      if (mostrar) visiveis++;
    }

    if (summaryEl) {
      summaryEl.innerHTML = `Exibindo <strong>${visiveis}</strong> de ${cards.length} imóveis`;
    }
    if (emptyEl) {
      emptyEl.hidden = visiveis > 0;
    }
  }

  function limparFiltros() {
    if (inputBusca) inputBusca.value = "";
    multiSelects.forEach((ms) => {
      ms.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
        cb.checked = false;
      });
      atualizarRotuloMultiSelect(ms);
    });
    fecharMenus();
    aplicarFiltros();
  }

  inputBusca?.addEventListener("input", aplicarFiltros);
  btnLimpar?.addEventListener("click", limparFiltros);
  btnResetEmpty?.addEventListener("click", limparFiltros);

  // Modal + Galeria (imagens + vídeo)
  const modal = document.getElementById("property-modal");
  const modalClose = document.getElementById("modal-close");
  const stageEl = document.getElementById("gallery-stage");
  const zoomBtn = document.getElementById("gallery-zoom-btn");
  const controlsEl = document.getElementById("gallery-controls");
  const counterEl = document.getElementById("gallery-counter");
  const prevBtn = document.getElementById("gallery-prev");
  const nextBtn = document.getElementById("gallery-next");
  const thumbsEl = document.getElementById("gallery-thumbs");

  // Lightbox (foto ampliada)
  const lightbox = document.getElementById("image-lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxCounter = document.getElementById("lightbox-counter");
  const lightboxClose = document.getElementById("lightbox-close");
  const lightboxPrev = document.getElementById("lightbox-prev");
  const lightboxNext = document.getElementById("lightbox-next");

  const modalTipos = document.getElementById("modal-tipos");
  const modalLocation = document.getElementById("modal-location");
  const modalTitle = document.getElementById("modal-title");
  const modalPrice = document.getElementById("modal-price");
  const modalSpecs = document.getElementById("modal-specs");
  const modalDesc = document.getElementById("modal-description");
  const modalWhatsapp = document.getElementById("modal-whatsapp");
  const modalInstagram = document.getElementById("modal-instagram");

  let midiasAtuais = [];
  let indiceAtual = 0;

  function obterIndicesImagens() {
    const idxs = [];
    midiasAtuais.forEach((m, i) => {
      if (m.kind === "image") idxs.push(i);
    });
    return idxs;
  }

  function renderLightbox() {
    if (!lightbox || !lightboxImg) return;
    const item = midiasAtuais[indiceAtual];
    if (!item || item.kind !== "image") {
      fecharLightbox();
      return;
    }
    lightboxImg.src = item.src;
    lightboxImg.alt = item.alt || "Foto ampliada do imóvel";

    const imgIndices = obterIndicesImagens();
    const pos = imgIndices.indexOf(indiceAtual) + 1;
    if (lightboxCounter) {
      lightboxCounter.textContent =
        imgIndices.length > 1 ? `Foto ${pos} de ${imgIndices.length}` : "";
    }
    const multi = imgIndices.length > 1;
    if (lightboxPrev) lightboxPrev.hidden = !multi;
    if (lightboxNext) lightboxNext.hidden = !multi;
  }

  function abrirLightbox() {
    const item = midiasAtuais[indiceAtual];
    if (!lightbox || !item || item.kind !== "image") return;
    renderLightbox();
    lightbox.hidden = false;
    lightboxClose?.focus();
  }

  function fecharLightbox() {
    if (!lightbox || lightbox.hidden) return;
    lightbox.hidden = true;
    zoomBtn?.focus();
  }

  function navegarLightbox(delta) {
    const imgIndices = obterIndicesImagens();
    if (imgIndices.length <= 1) return;
    const curPos = imgIndices.indexOf(indiceAtual);
    const nextPos = (curPos + delta + imgIndices.length) % imgIndices.length;
    indiceAtual = imgIndices[nextPos];
    renderSlide();
    renderLightbox();
  }

  function renderSlide() {
    if (!stageEl || !midiasAtuais.length) return;
    const item = midiasAtuais[indiceAtual];
    stageEl.innerHTML = "";

    if (item.kind === "video") {
      const video = document.createElement("video");
      video.src = item.src;
      if (item.poster) video.poster = item.poster;
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      stageEl.appendChild(video);
      if (zoomBtn) zoomBtn.hidden = true;
    } else {
      const img = document.createElement("img");
      img.src = item.src;
      img.alt = item.alt || "Foto do imóvel";
      img.title = "Clique para ampliar";
      img.addEventListener("click", abrirLightbox);
      stageEl.appendChild(img);
      if (zoomBtn) zoomBtn.hidden = false;
    }

    if (counterEl) {
      counterEl.textContent = `${indiceAtual + 1} / ${midiasAtuais.length}`;
    }
    if (controlsEl) {
      controlsEl.style.display = midiasAtuais.length > 1 ? "flex" : "none";
    }

    const thumbButtons = thumbsEl?.querySelectorAll(".gallery-thumb") || [];
    thumbButtons.forEach((btn, idx) => {
      btn.classList.toggle("active", idx === indiceAtual);
    });
  }

  function renderThumbs() {
    if (!thumbsEl) return;
    thumbsEl.innerHTML = "";
    if (midiasAtuais.length <= 1) return;

    midiasAtuais.forEach((item, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "gallery-thumb" + (idx === indiceAtual ? " active" : "");
      btn.setAttribute("aria-label", `Abrir mídia ${idx + 1}`);
      if (item.kind === "video") {
        btn.textContent = "▶ Vídeo";
      } else {
        const img = document.createElement("img");
        img.src = item.src;
        img.alt = "";
        btn.appendChild(img);
      }
      btn.addEventListener("click", () => {
        indiceAtual = idx;
        renderSlide();
      });
      thumbsEl.appendChild(btn);
    });
  }

  function abrirModal(imovelId) {
    const im = imoveisMap.get(imovelId);
    if (!im || !modal) return;
    fecharMenus();

    midiasAtuais = [];
    for (const vid of im.videos || []) {
      midiasAtuais.push({ kind: "video", src: vid.src, poster: vid.poster });
    }
    for (const img of im.imagens || []) {
      midiasAtuais.push({ kind: "image", src: img.src, alt: img.alt });
    }
    indiceAtual = 0;

    if (modalTipos) {
      modalTipos.innerHTML = "";
      const tags = im.tags_tipo?.length ? im.tags_tipo : [im.tipo || "Imóvel"];
      tags.forEach((tag) => {
        const span = document.createElement("span");
        span.className = "badge " + (tag === "Lançamento" ? "badge-launch" : "badge-type");
        span.textContent = tag;
        modalTipos.appendChild(span);
      });
      const fins = im.finalidades?.length ? im.finalidades : ["Venda"];
      fins.forEach((fin) => {
        const span = document.createElement("span");
        span.className = "badge " + (fin === "Aluguel" ? "badge-rent" : "badge-sale");
        span.textContent = fin;
        modalTipos.appendChild(span);
      });
    }

    modalLocation.textContent = `${im.localidade || im.bairro || "Natal-RN e Região"} · ${im.cidade || "Natal-RN e Região"}`;
    modalTitle.textContent = im.titulo || "Imóvel";
    modalPrice.textContent = im.preco || "Sob consulta";
    modalDesc.textContent =
      im.descricao_limpa ||
      "Entre em contato pelo WhatsApp para mais informações sobre este imóvel.";

    modalSpecs.innerHTML = "";
    [im.quartos, im.vagas, im.metragem].filter(Boolean).forEach((spec) => {
      const li = document.createElement("li");
      li.textContent = spec;
      modalSpecs.appendChild(li);
    });

    modalWhatsapp.href = im.whatsapp_url || "#";
    modalInstagram.href = im.url_instagram || "#";

    renderThumbs();
    renderSlide();

    modal.hidden = false;
    document.body.style.overflow = "hidden";
    modalClose?.focus();
  }

  function fecharModal() {
    if (!modal) return;
    if (lightbox && !lightbox.hidden) lightbox.hidden = true;
    const video = stageEl?.querySelector("video");
    if (video) video.pause();
    modal.hidden = true;
    document.body.style.overflow = "";
  }

  zoomBtn?.addEventListener("click", abrirLightbox);
  lightboxClose?.addEventListener("click", fecharLightbox);
  lightboxPrev?.addEventListener("click", () => navegarLightbox(-1));
  lightboxNext?.addEventListener("click", () => navegarLightbox(1));
  lightbox?.addEventListener("click", (e) => {
    if (e.target === lightbox) fecharLightbox();
  });

  cards.forEach((card) => {
    card.addEventListener("click", () => abrirModal(card.dataset.id));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        abrirModal(card.dataset.id);
      }
    });
  });

  prevBtn?.addEventListener("click", () => {
    if (!midiasAtuais.length) return;
    indiceAtual = (indiceAtual - 1 + midiasAtuais.length) % midiasAtuais.length;
    renderSlide();
  });

  nextBtn?.addEventListener("click", () => {
    if (!midiasAtuais.length) return;
    indiceAtual = (indiceAtual + 1) % midiasAtuais.length;
    renderSlide();
  });

  modalClose?.addEventListener("click", fecharModal);
  modal?.addEventListener("click", (e) => {
    if (e.target === modal) fecharModal();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      fecharMenus();
    }
    if (lightbox && !lightbox.hidden) {
      if (e.key === "Escape") fecharLightbox();
      if (e.key === "ArrowLeft") navegarLightbox(-1);
      if (e.key === "ArrowRight") navegarLightbox(1);
      return;
    }
    if (modal?.hidden) return;
    if (e.key === "Escape") fecharModal();
    if (e.key === "ArrowLeft") prevBtn?.click();
    if (e.key === "ArrowRight") nextBtn?.click();
  });

  // Permite abrir direto via hash #imovel-<id> (usado no Schema.org JSON-LD)
  if (window.location.hash.startsWith("#imovel-")) {
    const id = window.location.hash.replace("#imovel-", "");
    if (imoveisMap.has(id)) abrirModal(id);
  }
})();
