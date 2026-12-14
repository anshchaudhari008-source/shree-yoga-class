/**
 * Shree Yoga Class — Client Private Video Player Controller
 * Sends server-side heartbeats, resumes from last watched position on interruption,
 * and locks playback immediately when the server marks the link COMPLETED.
 */
(function () {
  "use strict";

  var wrapper = document.getElementById("clientPlayerWrapper");
  if (!wrapper) return;

  var sessionToken = wrapper.getAttribute("data-session-token");
  var resumeAt = parseFloat(wrapper.getAttribute("data-resume-at") || "0") || 0;
  var progressUrl = wrapper.getAttribute("data-progress-url");
  var refreshUrl = wrapper.getAttribute("data-refresh-url");
  var playbackKind = wrapper.getAttribute("data-playback-kind");
  var completedBanner = document.getElementById("watchCompletedBanner");
  var playbackErrorBanner = document.getElementById("watchPlaybackError");
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

  var isCompleted = false;
  var lastReportedAtMs = Date.now();
  var lastCurrentTime = resumeAt;
  var lastDuration = 0;

  function showCompletedState() {
    if (isCompleted) return;
    isCompleted = true;
    wrapper.classList.add("hidden");
    if (completedBanner) completedBanner.classList.remove("hidden");
  }

  function sendProgress(currentTime, duration, ended, keepalive) {
    if (isCompleted && !ended) return;
    var nowMs = Date.now();
    var deltaSec = Math.max(0, Math.min(30, (nowMs - lastReportedAtMs) / 1000));
    lastReportedAtMs = nowMs;

    var payload = JSON.stringify({
      session_token: sessionToken,
      current_time: currentTime || 0,
      duration: duration || 0,
      delta_seconds: deltaSec,
      ended: Boolean(ended),
    });

    fetch(progressUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken,
      },
      body: payload,
      keepalive: Boolean(keepalive),
    })
      .then(function (resp) {
        if (resp.status === 403 || resp.status === 409) {
          showCompletedState();
          return null;
        }
        return resp.json();
      })
      .then(function (data) {
        if (data && data.completed) {
          if (ended) {
            setTimeout(showCompletedState, 800);
          } else {
            showCompletedState();
          }
        }
      })
      .catch(function () {});
  }

  // Local / Signed-stream HTML5 video mode
  var videoEl = document.getElementById("privateYogaVideo");
  if (videoEl) {
    var sourceEl = videoEl.querySelector("source");
    var refreshedOnce = false;

    function handleStreamError() {
      if (isCompleted) return;
      if (!refreshedOnce && refreshUrl) {
        refreshedOnce = true;
        fetch(refreshUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ session_token: sessionToken }),
        })
          .then(function (resp) {
            return resp.ok ? resp.json() : null;
          })
          .then(function (data) {
            if (data && data.ok && data.playback && data.playback.stream_url) {
              if (sourceEl) {
                sourceEl.src = data.playback.stream_url;
              } else {
                videoEl.src = data.playback.stream_url;
              }
              videoEl.load();
              return;
            }
            if (playbackErrorBanner) playbackErrorBanner.classList.remove("hidden");
          })
          .catch(function () {
            if (playbackErrorBanner) playbackErrorBanner.classList.remove("hidden");
          });
        return;
      }
      if (playbackErrorBanner) playbackErrorBanner.classList.remove("hidden");
    }

    videoEl.addEventListener("error", handleStreamError);
    if (sourceEl) {
      sourceEl.addEventListener("error", handleStreamError);
    }

    videoEl.addEventListener("loadeddata", function () {
      if (playbackErrorBanner) playbackErrorBanner.classList.add("hidden");
    });

    videoEl.addEventListener("contextmenu", function (e) {
      e.preventDefault();
    });

    videoEl.addEventListener("loadedmetadata", function () {
      lastDuration = videoEl.duration || 0;
      if (resumeAt > 2 && lastDuration > 0 && resumeAt < lastDuration - 2) {
        try {
          videoEl.currentTime = resumeAt;
        } catch (_) {}
      }
    });

    var lastHeartbeatSent = 0;
    videoEl.addEventListener("timeupdate", function () {
      if (isCompleted) return;
      lastCurrentTime = videoEl.currentTime || 0;
      lastDuration = videoEl.duration || lastDuration || 0;

      var now = Date.now();
      if (now - lastHeartbeatSent >= 5000) {
        lastHeartbeatSent = now;
        sendProgress(lastCurrentTime, lastDuration, false, false);
      }
    });

    videoEl.addEventListener("pause", function () {
      if (!isCompleted && !videoEl.ended) {
        sendProgress(videoEl.currentTime || 0, videoEl.duration || lastDuration || 0, false, false);
      }
    });

    videoEl.addEventListener("ended", function () {
      var dur = videoEl.duration || lastDuration || lastCurrentTime || 1;
      sendProgress(dur, dur, true, true);
    });

    window.addEventListener("pagehide", function () {
      if (!isCompleted) {
        sendProgress(lastCurrentTime, lastDuration, false, true);
      }
    });
  }

  // Cloudflare Stream iframe SDK mode
  var cfIframe = document.getElementById("cfStreamPlayer");
  if (playbackKind === "cloudflare_iframe" && cfIframe && typeof window.Stream === "function") {
    var cfPlayer = window.Stream(cfIframe);
    var lastCfHeartbeat = 0;

    cfPlayer.addEventListener("loadedmetadata", function () {
      lastDuration = cfPlayer.duration || 0;
      if (resumeAt > 2 && lastDuration > 0 && resumeAt < lastDuration - 2) {
        cfPlayer.currentTime = resumeAt;
      }
    });

    cfPlayer.addEventListener("timeupdate", function () {
      if (isCompleted) return;
      lastCurrentTime = cfPlayer.currentTime || 0;
      lastDuration = cfPlayer.duration || lastDuration || 0;
      var now = Date.now();
      if (now - lastCfHeartbeat >= 5000) {
        lastCfHeartbeat = now;
        sendProgress(lastCurrentTime, lastDuration, false, false);
      }
    });

    cfPlayer.addEventListener("ended", function () {
      var dur = cfPlayer.duration || lastDuration || lastCurrentTime || 1;
      sendProgress(dur, dur, true, true);
    });

    window.addEventListener("pagehide", function () {
      if (!isCompleted) {
        sendProgress(lastCurrentTime, lastDuration, false, true);
      }
    });
  }
})();
