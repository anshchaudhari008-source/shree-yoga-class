/**
 * Shree Yoga Class — Lightweight 3D Depth & Calm Ambient Wellness Motion
 * - Respects prefers-reduced-motion and coarse/touch pointers.
 * - Uses GPU-composited transforms and requestAnimationFrame with tab-visibility pause.
 */
(function () {
  "use strict";

  var prefersReduced =
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var isCoarsePointer =
    window.matchMedia &&
    window.matchMedia("(pointer: coarse)").matches;

  if (prefersReduced) {
    return;
  }

  // 1. Subtle 3D Tilt & Depth on Desktop Pointer Devices Only
  if (!isCoarsePointer) {
    var tiltTargets = document.querySelectorAll("[data-tilt-3d]");
    tiltTargets.forEach(function (el) {
      var mode = el.getAttribute("data-tilt-3d") || "card";
      var maxDeg = mode === "portrait" ? 4.5 : 2.6;
      var liftPx = mode === "portrait" ? -4 : -5;
      var rafId = null;

      el.addEventListener("mousemove", function (evt) {
        if (rafId) cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(function () {
          var rect = el.getBoundingClientRect();
          if (!rect.width || !rect.height) return;
          var nx = (evt.clientX - rect.left) / rect.width - 0.5;
          var ny = (evt.clientY - rect.top) / rect.height - 0.5;
          var rotY = (nx * maxDeg * 2).toFixed(2);
          var rotX = (-ny * maxDeg * 2).toFixed(2);
          el.style.transform =
            "perspective(900px) translateY(" +
            liftPx +
            "px) rotateX(" +
            rotX +
            "deg) rotateY(" +
            rotY +
            "deg)";
        });
      });

      el.addEventListener("mouseleave", function () {
        if (rafId) cancelAnimationFrame(rafId);
        el.style.transform = "";
      });
    });
  }

  // 2. Calm Ambient Floating Golden Motes on Hero & Intro Canvases
  var canvases = document.querySelectorAll(".ambient-particles-canvas");
  if (!canvases.length) return;

  var isSmallScreen = window.innerWidth < 768;
  var activeAnimations = [];

  canvases.forEach(function (canvas) {
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var count = isSmallScreen ? 8 : 16;
    var width = 0;
    var height = 0;
    var motes = [];

    function resize() {
      var parent = canvas.parentElement;
      if (!parent) return;
      var rect = parent.getBoundingClientRect();
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, rect.width);
      height = Math.max(1, rect.height);
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function initMotes() {
      motes = [];
      for (var i = 0; i < count; i++) {
        motes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          r: 1.2 + Math.random() * 2.4,
          vy: -(0.14 + Math.random() * 0.24),
          vx: (Math.random() - 0.5) * 0.14,
          alpha: 0.16 + Math.random() * 0.34,
          phase: Math.random() * Math.PI * 2,
        });
      }
    }

    resize();
    initMotes();
    window.addEventListener("resize", resize);

    var frameId = null;
    function tick() {
      if (document.hidden) {
        frameId = null;
        return;
      }
      ctx.clearRect(0, 0, width, height);
      for (var i = 0; i < motes.length; i++) {
        var m = motes[i];
        m.phase += 0.015;
        m.x += m.vx + Math.sin(m.phase) * 0.12;
        m.y += m.vy;
        if (m.y < -8) {
          m.y = height + 8;
          m.x = Math.random() * width;
        }
        if (m.x < -8) m.x = width + 8;
        if (m.x > width + 8) m.x = -8;

        var pulse = m.alpha * (0.7 + 0.3 * Math.sin(m.phase * 1.4));
        ctx.beginPath();
        ctx.arc(m.x, m.y, m.r, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(232, 202, 128, " + pulse.toFixed(3) + ")";
        ctx.fill();
      }
      frameId = requestAnimationFrame(tick);
    }

    function start() {
      if (!frameId && !document.hidden) {
        frameId = requestAnimationFrame(tick);
      }
    }

    activeAnimations.push(start);
    start();
  });

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      activeAnimations.forEach(function (fn) {
        fn();
      });
    }
  });
})();
