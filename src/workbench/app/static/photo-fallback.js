// v5.40.2 (20 Oct 2026): a photograph that storage cannot serve never shows a broken-image icon.
// The card, row or page keeps its initial tile instead. Loaded in <head>, before any image, and listening in the
// capture phase because an image's error event does not bubble. No inline handler, so a strict CSP still allows it.
(function () {
  function ours(img) {
    return img && img.tagName === "IMG" && (img.getAttribute("src") || "").indexOf("/images/") === 0;
  }
  function gone(img) {
    var fig = img.closest ? img.closest("figure.photo") : null;
    (fig || img).remove();
  }
  document.addEventListener("error", function (e) { if (ours(e.target)) { gone(e.target); } }, true);
  document.addEventListener("DOMContentLoaded", function () {
    Array.prototype.slice.call(document.images).forEach(function (img) {
      if (ours(img) && img.complete && img.naturalWidth === 0) { gone(img); }
    });
  });
})();
