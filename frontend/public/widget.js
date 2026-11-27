/*!
 * SupportDesk AI chat widget (no dependencies)
 * <script src="https://HOST/widget.js" data-company="acme" data-color="#4f46e5" data-title="Need help?" async></script>
 */
(function () {
  "use strict";
  if (window.__supportdeskWidget) return;
  window.__supportdeskWidget = true;

  var script =
    document.currentScript ||
    (function () {
      var all = document.getElementsByTagName("script");
      for (var i = all.length - 1; i >= 0; i--) if (/widget\.js(\?|$)/.test(all[i].src)) return all[i];
      return null;
    })();
  if (!script) return;

  var host = new URL(script.src, window.location.href).origin;
  var company = script.getAttribute("data-company") || "acme";
  var color = script.getAttribute("data-color") || "#4f46e5";
  var title = script.getAttribute("data-title") || "";
  if (!/^#[0-9a-f]{3,8}$/i.test(color)) color = "#4f46e5";

  var src =
    host +
    "/#/widget?company=" + encodeURIComponent(company) +
    "&color=" + encodeURIComponent(color) +
    (title ? "&title=" + encodeURIComponent(title) : "");

  var css =
    ".sd-launcher{position:fixed;right:20px;bottom:20px;width:58px;height:58px;border-radius:50%;border:0;cursor:pointer;" +
    "box-shadow:0 10px 25px rgba(15,23,42,.25);display:flex;align-items:center;justify-content:center;z-index:2147483000;" +
    "transition:transform .2s ease,box-shadow .2s ease;color:#fff}" +
    ".sd-launcher:hover{transform:scale(1.06);box-shadow:0 14px 30px rgba(15,23,42,.3)}" +
    ".sd-launcher:focus-visible{outline:3px solid rgba(99,102,241,.5);outline-offset:3px}" +
    ".sd-launcher svg{width:26px;height:26px;transition:transform .25s ease,opacity .2s ease;position:absolute}" +
    ".sd-launcher .sd-close{opacity:0;transform:rotate(-90deg)}" +
    ".sd-open .sd-launcher .sd-chat{opacity:0;transform:rotate(90deg)}" +
    ".sd-open .sd-launcher .sd-close{opacity:1;transform:none}" +
    ".sd-dot{position:absolute;top:3px;right:3px;width:12px;height:12px;border-radius:50%;background:#ef4444;border:2px solid #fff}" +
    ".sd-dot:after{content:'';position:absolute;inset:-2px;border-radius:50%;background:#ef4444;animation:sd-ping 1.6s cubic-bezier(0,0,.2,1) infinite}" +
    ".sd-open .sd-dot{display:none}" +
    "@keyframes sd-ping{75%,100%{transform:scale(2.2);opacity:0}}" +
    ".sd-frame{position:fixed;right:20px;bottom:92px;width:380px;height:600px;max-height:calc(100vh - 112px);border:0;" +
    "border-radius:16px;box-shadow:0 20px 50px rgba(15,23,42,.3);z-index:2147483000;background:#fff;opacity:0;" +
    "transform:translateY(12px) scale(.98);pointer-events:none;transition:opacity .2s ease,transform .2s ease;color-scheme:normal}" +
    ".sd-open .sd-frame{opacity:1;transform:none;pointer-events:auto}" +
    "@media (max-width:640px){.sd-frame{right:0;bottom:0;width:100vw;height:100%;max-height:none;border-radius:0}" +
    ".sd-open .sd-launcher{display:none}}";

  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var root = document.createElement("div");
  root.className = "sd-root";

  var frame = null;
  var launcher = document.createElement("button");
  launcher.className = "sd-launcher";
  launcher.type = "button";
  launcher.style.background = color;
  launcher.setAttribute("aria-label", "Open support chat");
  launcher.setAttribute("aria-expanded", "false");
  launcher.innerHTML =
    '<svg class="sd-chat" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>' +
    '<svg class="sd-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">' +
    '<path d="M18 6 6 18M6 6l12 12"/></svg>' +
    '<span class="sd-dot"></span>';

  function ensureFrame() {
    if (frame) return;
    frame = document.createElement("iframe");
    frame.className = "sd-frame";
    frame.src = src;
    frame.title = "Support chat";
    frame.allow = "microphone; clipboard-write";
    root.appendChild(frame);
  }

  function setOpen(open) {
    if (open) ensureFrame();
    root.classList.toggle("sd-open", open);
    launcher.setAttribute("aria-expanded", String(open));
    launcher.setAttribute("aria-label", open ? "Close support chat" : "Open support chat");
  }

  launcher.addEventListener("click", function () {
    setOpen(!root.classList.contains("sd-open"));
  });

  window.addEventListener("message", function (e) {
    if (e.origin !== host) return;
    if (e.data && e.data.type === "supportdesk:close") setOpen(false);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && root.classList.contains("sd-open")) setOpen(false);
  });

  root.appendChild(launcher);
  (document.body || document.documentElement).appendChild(root);

  window.SupportDesk = {
    open: function () { setOpen(true); },
    close: function () { setOpen(false); },
  };
})();
