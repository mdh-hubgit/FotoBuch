(function () {
  "use strict";

  const data = window.FOTOBOOK || { pages: [] };
  const pages = Array.isArray(data.pages) ? data.pages : [];
  const app = document.getElementById("app");
  const bookEl = document.getElementById("book");
  const loading = document.getElementById("loading");
  const slider = document.getElementById("slider");
  const currentEl = document.getElementById("page-current");
  const totalEl = document.getElementById("page-total");
  const prevBtn = document.getElementById("prev");
  const nextBtn = document.getElementById("next");
  const thumbnails = document.getElementById("thumbnails");
  const thumbnailsGrid = document.getElementById("thumbnails-grid");
  const thumbnailsToggle = document.getElementById("thumbnails-toggle");
  const thumbnailsClose = document.getElementById("thumbnails-close");
  const fullscreenBtn = document.getElementById("fullscreen-toggle");

  if (!bookEl || !window.St || !window.St.PageFlip || pages.length === 0) {
    if (loading) {
      loading.innerHTML = "<p>Dieses Fotobuch konnte nicht geladen werden.</p>";
    }
    return;
  }

  // Build one page element per image.  Hard pages are used for the cover.
  pages.forEach(function (page, index) {
    const pageEl = document.createElement("div");
    pageEl.className = "page" + (page.blank ? " blank" : "");
    pageEl.dataset.density = page.density || "soft";
    if (page.src) {
      const img = document.createElement("img");
      img.src = page.src;
      img.alt = page.label || "Seite " + (index + 1);
      img.draggable = false;
      img.loading = index < 4 ? "eager" : "lazy";
      img.decoding = "async";
      img.addEventListener("error", function () {
        pageEl.classList.add("image-error");
      });
      pageEl.appendChild(img);
    }
    bookEl.appendChild(pageEl);
  });

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pageFlip = new St.PageFlip(bookEl, {
    width: 600,
    height: 600,
    size: "stretch",
    minWidth: 280,
    maxWidth: 1500,
    minHeight: 280,
    maxHeight: 1500,
    autoSize: true,
    drawShadow: true,
    maxShadowOpacity: 0.42,
    flippingTime: reduceMotion ? 1 : 760,
    usePortrait: true,
    showCover: true,
    mobileScrollSupport: false,
    swipeDistance: 20,
    clickEventForward: true,
    useMouseEvents: true,
    disableFlipByClick: false,
    startPage: 0,
  });

  let ready = false;
  let hideTimer = null;

  function pageLabel(index) {
    if (index < 0 || index >= pages.length) return "";
    return pages[index].label || "";
  }

  function updateUI(index) {
    if (!ready) return;
    const total = pages.length;
    const safeIndex = Math.max(0, Math.min(index, total - 1));
    const orientation = pageFlip.getOrientation();
    let label = pageLabel(safeIndex);
    // With showCover the cover is displayed alone; interior pages are paired
    // as (1,2), (3,4), ... starting with an odd index.
    if (orientation === "landscape" && safeIndex % 2 === 1 && safeIndex + 1 < total) {
      const nextLabel = pageLabel(safeIndex + 1);
      if (label && nextLabel) label += " – " + nextLabel;
    }
    if (!label) label = "Seite " + (safeIndex + 1);
    if (currentEl) currentEl.textContent = label;
    if (totalEl) totalEl.textContent = String(total);
    if (slider) {
      slider.value = String(safeIndex + 1);
      slider.setAttribute("aria-valuetext", label);
    }
    if (prevBtn) prevBtn.disabled = safeIndex <= 0;
    if (nextBtn) nextBtn.disabled = safeIndex >= total - 1;
    updateThumbnailSelection(safeIndex);
  }

  function updateThumbnailSelection(index) {
    if (!thumbnailsGrid) return;
    const items = thumbnailsGrid.querySelectorAll(".thumbnail");
    items.forEach(function (item, itemIndex) {
      item.classList.toggle("is-current", itemIndex === index);
    });
  }

  function showUI() {
    app.classList.remove("ui-hidden");
    if (hideTimer) window.clearTimeout(hideTimer);
    hideTimer = window.setTimeout(function () {
      if (!thumbnails || thumbnails.hidden) app.classList.add("ui-hidden");
    }, 3600);
  }

  function finishLoading() {
    if (ready) return;
    ready = true;
    if (loading) {
      loading.classList.add("hidden");
      window.setTimeout(function () {
        if (loading && loading.parentNode) loading.remove();
      }, 360);
    }
    updateUI(pageFlip.getCurrentPageIndex());
    showUI();
  }

  pageFlip.on("init", function (event) {
    finishLoading();
    updateUI(event && typeof event.data === "number" ? event.data : pageFlip.getCurrentPageIndex());
  });
  pageFlip.on("flip", function (event) {
    updateUI(typeof event.data === "number" ? event.data : pageFlip.getCurrentPageIndex());
    showUI();
  });
  pageFlip.on("changeOrientation", function () {
    updateUI(pageFlip.getCurrentPageIndex());
  });

  pageFlip.loadFromHTML(document.querySelectorAll(".page"));

  // Some mobile browsers do not fire init reliably before the first paint.
  window.setTimeout(finishLoading, 2500);

  if (prevBtn) {
    prevBtn.addEventListener("click", function () {
      pageFlip.turnToPrevPage();
      showUI();
    });
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", function () {
      pageFlip.turnToNextPage();
      showUI();
    });
  }
  if (slider) {
    slider.addEventListener("input", function () {
      const target = Math.max(0, Math.min(Number(slider.value) - 1, pages.length - 1));
      pageFlip.turnToPage(target);
      updateUI(target);
      showUI();
    });
  }

  window.addEventListener("keydown", function (event) {
    if (event.target && /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName)) return;
    if (event.key === "ArrowLeft") {
      pageFlip.turnToPrevPage();
      showUI();
    } else if (event.key === "ArrowRight") {
      pageFlip.turnToNextPage();
      showUI();
    } else if (event.key === "Home") {
      pageFlip.turnToPage(0);
      showUI();
    } else if (event.key === "End") {
      pageFlip.turnToPage(pages.length - 1);
      showUI();
    } else if (event.key === "Escape" && thumbnails && !thumbnails.hidden) {
      closeThumbnails();
    }
  });

  window.addEventListener("pointermove", showUI, { passive: true });
  window.addEventListener("touchstart", showUI, { passive: true });
  window.addEventListener("resize", function () {
    updateUI(pageFlip.getCurrentPageIndex());
  });

  function openThumbnails() {
    if (!thumbnails) return;
    if (!thumbnailsGrid.dataset.built) {
      pages.forEach(function (page, index) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "thumbnail";
        button.setAttribute("aria-label", page.label || "Seite " + (index + 1));
        if (page.src) {
          const img = document.createElement("img");
          img.src = page.src;
          img.alt = "";
          img.loading = "lazy";
          img.decoding = "async";
          button.appendChild(img);
        }
        if (page.label) {
          const label = document.createElement("span");
          label.textContent = page.label;
          button.appendChild(label);
        }
        button.addEventListener("click", function () {
          pageFlip.turnToPage(index);
          updateUI(index);
          closeThumbnails();
        });
        thumbnailsGrid.appendChild(button);
      });
      thumbnailsGrid.dataset.built = "1";
    }
    thumbnails.hidden = false;
    updateThumbnailSelection(pageFlip.getCurrentPageIndex());
    showUI();
  }

  function closeThumbnails() {
    if (thumbnails) thumbnails.hidden = true;
    updateUI(pageFlip.getCurrentPageIndex());
    showUI();
  }

  if (thumbnailsToggle) thumbnailsToggle.addEventListener("click", openThumbnails);
  if (thumbnailsClose) thumbnailsClose.addEventListener("click", closeThumbnails);

  if (fullscreenBtn) {
    if (!document.documentElement.requestFullscreen) {
      fullscreenBtn.hidden = true;
    } else {
      fullscreenBtn.addEventListener("click", function () {
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(function () {});
        } else {
          document.documentElement.requestFullscreen().catch(function () {});
        }
      });
      document.addEventListener("fullscreenchange", function () {
        fullscreenBtn.setAttribute(
          "aria-label",
          document.fullscreenElement ? "Vollbild beenden" : "Vollbild"
        );
      });
    }
  }

  showUI();
})();
