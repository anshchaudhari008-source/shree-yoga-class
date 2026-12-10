/**
 * Shree Yoga Class — Admin Dashboard Interactivity
 * Mobile navigation drawer, AJAX upload progress, WhatsApp live link updates, copy buttons.
 */
(function () {
  "use strict";

  // Prevent stale Back-Forward Cache (BFCache) exposure of protected admin pages after logout
  window.addEventListener("pageshow", function (evt) {
    if (evt.persisted) {
      window.location.reload();
    }
  });

  // 1. Mobile Sidebar Drawer
  var sidebar = document.getElementById("adminSidebar");
  var backdrop = document.getElementById("sidebarBackdrop");
  var toggleBtn = document.getElementById("sidebarToggle");
  var closeBtn = document.getElementById("sidebarClose");

  function openSidebar() {
    if (!sidebar) return;
    sidebar.classList.add("open");
    if (backdrop) backdrop.classList.add("open");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "true");
    document.body.style.overflow = "hidden";
  }

  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "false");
    document.body.style.overflow = "";
  }

  if (toggleBtn) toggleBtn.addEventListener("click", openSidebar);
  if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
  if (backdrop) backdrop.addEventListener("click", closeSidebar);

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closeSidebar();
  });

  // 2. Copy to Clipboard buttons (supports input, textarea, and <a href> hyperlinks)
  function escapeHtmlText(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function linkifyToHtml(text) {
    var escaped = escapeHtmlText(text);
    var urlPattern = /(https?:\/\/[^\s<>"']+)/g;
    return escaped
      .replace(urlPattern, function (url) {
        return '<a href="' + url + '" style="color:#1d4ed8;text-decoration:underline;">' + url + "</a>";
      })
      .replace(/\n/g, "<br>");
  }

  document.querySelectorAll(".copy-link-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.getAttribute("data-copy-text");
      if (!text) {
        var targetId = btn.getAttribute("data-copy-target");
        var targetEl = targetId ? document.getElementById(targetId) : null;
        if (targetEl) {
          text = targetEl.value || targetEl.getAttribute("href") || targetEl.textContent || "";
        }
      }
      if (!text) return;

      var originalLabel = btn.textContent;
      function markCopied() {
        btn.textContent = "Copied!";
        btn.classList.add("copied");
        setTimeout(function () {
          btn.textContent = originalLabel;
          btn.classList.remove("copied");
        }, 1800);
      }

      if (navigator.clipboard && navigator.clipboard.write && typeof ClipboardItem !== "undefined") {
        var plainBlob = new Blob([text], { type: "text/plain" });
        var htmlBlob = new Blob([linkifyToHtml(text)], { type: "text/html" });
        navigator.clipboard
          .write([new ClipboardItem({ "text/plain": plainBlob, "text/html": htmlBlob })])
          .then(markCopied)
          .catch(function () {
            if (navigator.clipboard && navigator.clipboard.writeText) {
              navigator.clipboard.writeText(text).then(markCopied).catch(function () {
                fallbackCopy(text);
                markCopied();
              });
            } else {
              fallbackCopy(text);
              markCopied();
            }
          });
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(markCopied).catch(function () {
          fallbackCopy(text);
          markCopied();
        });
      } else {
        fallbackCopy(text);
        markCopied();
      }
    });
  });

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
    } catch (_) {}
    document.body.removeChild(ta);
  }

  // 3. Editable WhatsApp message syncs wa.me href and clickable link preview dynamically
  var waTextarea = document.getElementById("whatsappMessageBox");
  var waSendBtn = document.getElementById("sendWhatsappBtn");
  var waPreviewBox = document.getElementById("whatsappPreviewBox");

  function renderClickablePreview(container, messageText) {
    if (!container) return;
    while (container.firstChild) {
      container.removeChild(container.firstChild);
    }
    var urlRegex = /(https?:\/\/[^\s]+)/g;
    var lastIdx = 0;
    var match;
    while ((match = urlRegex.exec(messageText)) !== null) {
      if (match.index > lastIdx) {
        container.appendChild(document.createTextNode(messageText.slice(lastIdx, match.index)));
      }
      var anchor = document.createElement("a");
      anchor.href = match[1];
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.className = "private-watch-hyperlink";
      anchor.textContent = match[1];
      container.appendChild(anchor);
      lastIdx = match.index + match[1].length;
    }
    if (lastIdx < messageText.length) {
      container.appendChild(document.createTextNode(messageText.slice(lastIdx)));
    }
  }

  if (waTextarea && waSendBtn) {
    function syncWhatsappShare() {
      var rawPhone = waTextarea.getAttribute("data-phone") || "";
      var digits = rawPhone.replace(/\D/g, "");
      if (digits.length === 10) digits = "91" + digits;
      else if (digits.length === 11 && digits.indexOf("0") === 0) digits = "91" + digits.slice(1);
      var encoded = encodeURIComponent(waTextarea.value);
      waSendBtn.href = digits ? "https://wa.me/" + digits + "?text=" + encoded : "https://wa.me/?text=" + encoded;
      renderClickablePreview(waPreviewBox, waTextarea.value);
    }
    waTextarea.addEventListener("input", syncWhatsappShare);
    syncWhatsappShare();
  }

  // 4. Custom expiry toggle in Generate Link form
  var expirySelect = document.getElementById("expiry_preset");
  var customExpiryGroup = document.getElementById("customExpiryGroup");
  var customExpiryInput = document.getElementById("custom_expiry");
  if (expirySelect && customExpiryGroup) {
    function syncCustomExpiry() {
      var isCustom = expirySelect.value === "custom";
      customExpiryGroup.classList.toggle("hidden", !isCustom);
      if (customExpiryInput) customExpiryInput.required = isCustom;
    }
    expirySelect.addEventListener("change", syncCustomExpiry);
    syncCustomExpiry();
  }

  // 5. Video upload progress + drag-and-drop + client-side duration detection
  var uploadForm = document.getElementById("videoUploadForm");
  var videoInput = document.getElementById("video");
  var videoDropzone = document.getElementById("videoDropzone");
  var selectedVideoInfo = document.getElementById("selectedVideoInfo");
  var durationInput = document.getElementById("duration_seconds");

  function handleSelectedVideo(file) {
    if (!file) return;
    if (selectedVideoInfo) {
      var mb = (file.size / (1024 * 1024)).toFixed(1);
      selectedVideoInfo.textContent = "Selected: " + file.name + " (" + mb + " MB)";
      selectedVideoInfo.classList.remove("hidden");
    }
    if (videoDropzone) {
      videoDropzone.classList.add("has-file");
    }
    if (durationInput) {
      var tempVideo = document.createElement("video");
      tempVideo.preload = "metadata";
      tempVideo.onloadedmetadata = function () {
        URL.revokeObjectURL(tempVideo.src);
        if (tempVideo.duration && isFinite(tempVideo.duration)) {
          durationInput.value = Math.round(tempVideo.duration);
        }
      };
      tempVideo.src = URL.createObjectURL(file);
    }
  }

  if (videoInput) {
    videoInput.addEventListener("change", function () {
      var file = videoInput.files && videoInput.files[0];
      handleSelectedVideo(file);
    });
  }

  if (videoDropzone && videoInput) {
    ["dragenter", "dragover"].forEach(function (evtName) {
      videoDropzone.addEventListener(evtName, function (e) {
        e.preventDefault();
        videoDropzone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (evtName) {
      videoDropzone.addEventListener(evtName, function (e) {
        e.preventDefault();
        videoDropzone.classList.remove("is-dragover");
      });
    });
    videoDropzone.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length) {
        videoInput.files = files;
        handleSelectedVideo(files[0]);
      }
    });
  }

  if (uploadForm && window.XMLHttpRequest) {
    uploadForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var submitBtn = document.getElementById("uploadSubmitBtn");
      var progressWrap = document.getElementById("uploadProgressWrap");
      var progressBar = document.getElementById("uploadProgressBar");
      var progressPct = document.getElementById("uploadProgressPct");
      var progressLabel = document.getElementById("uploadProgressLabel");
      var errorBox = document.getElementById("uploadErrorBox");

      if (errorBox) {
        errorBox.classList.add("hidden");
        errorBox.textContent = "";
      }
      if (progressWrap) progressWrap.classList.remove("hidden");
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Uploading...";
      }

      var xhr = new XMLHttpRequest();
      xhr.open("POST", uploadForm.action, true);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");

      xhr.upload.addEventListener("progress", function (evt) {
        if (evt.lengthComputable && progressBar && progressPct) {
          var pct = Math.min(100, Math.round((evt.loaded / evt.total) * 100));
          progressBar.style.width = pct + "%";
          progressPct.textContent = pct + "%";
          if (pct === 100 && progressLabel) {
            progressLabel.textContent = "Processing & securing video...";
          }
        }
      });

      xhr.addEventListener("load", function () {
        var data = null;
        try {
          data = JSON.parse(xhr.responseText);
        } catch (_) {}

        if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
          if (progressLabel) progressLabel.textContent = "Video uploaded successfully!";
          window.location.href = data.redirect_url;
          return;
        }

        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = "Upload Video";
        }
        if (progressWrap) progressWrap.classList.add("hidden");
        if (errorBox) {
          errorBox.textContent = (data && data.error) ? data.error : "Upload failed. Please verify the file and try again.";
          errorBox.classList.remove("hidden");
        }
      });

      xhr.addEventListener("error", function () {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = "Upload Video";
        }
        if (progressWrap) progressWrap.classList.add("hidden");
        if (errorBox) {
          errorBox.textContent = "Network error during upload. Please try again.";
          errorBox.classList.remove("hidden");
        }
      });

      xhr.send(new FormData(uploadForm));
    });
  }

  // 6. Private Link Introduction Page Editor: dynamic qualifications + photo preview + live preview
  var introForm = document.getElementById("introEditorForm");
  var qualList = document.getElementById("qualificationsList");
  var addQualBtn = document.getElementById("addQualificationBtn");
  var ownerPhotoInput = document.getElementById("owner_photo");
  var ownerPhotoPreview = document.getElementById("introPhotoPreviewImg");
  var previewPhotoData = document.getElementById("previewPhotoData");

  function createQualificationRow(value) {
    var row = document.createElement("div");
    row.className = "qual-row";

    var input = document.createElement("input");
    input.type = "text";
    input.name = "qualifications[]";
    input.value = value || "";
    input.placeholder = "e.g., Certified Yoga Instructor";
    input.required = true;

    var controls = document.createElement("div");
    controls.className = "qual-row-controls";

    var upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "btn btn-outline btn-xs qual-move-up";
    upBtn.title = "Move Up";
    upBtn.setAttribute("aria-label", "Move qualification up");
    upBtn.innerHTML = "&uarr;";

    var downBtn = document.createElement("button");
    downBtn.type = "button";
    downBtn.className = "btn btn-outline btn-xs qual-move-down";
    downBtn.title = "Move Down";
    downBtn.setAttribute("aria-label", "Move qualification down");
    downBtn.innerHTML = "&darr;";

    var rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.className = "btn btn-danger-outline btn-xs qual-remove";
    rmBtn.title = "Remove";
    rmBtn.setAttribute("aria-label", "Remove qualification");
    rmBtn.innerHTML = "&times;";

    controls.appendChild(upBtn);
    controls.appendChild(downBtn);
    controls.appendChild(rmBtn);
    row.appendChild(input);
    row.appendChild(controls);
    return row;
  }

  if (qualList) {
    qualList.addEventListener("click", function (e) {
      var target = e.target;
      if (!target) return;
      var row = target.closest(".qual-row");
      if (!row) return;

      if (target.classList.contains("qual-remove")) {
        row.remove();
      } else if (target.classList.contains("qual-move-up")) {
        var prev = row.previousElementSibling;
        if (prev) qualList.insertBefore(row, prev);
      } else if (target.classList.contains("qual-move-down")) {
        var next = row.nextElementSibling;
        if (next) qualList.insertBefore(next, row);
      }
    });
  }

  if (addQualBtn && qualList) {
    addQualBtn.addEventListener("click", function () {
      var newRow = createQualificationRow("");
      qualList.appendChild(newRow);
      var inp = newRow.querySelector("input");
      if (inp) inp.focus();
    });
  }

  if (ownerPhotoInput && ownerPhotoPreview) {
    ownerPhotoInput.addEventListener("change", function () {
      var file = ownerPhotoInput.files && ownerPhotoInput.files[0];
      if (!file) return;
      var reader = new FileReader();
      reader.onload = function (evt) {
        if (evt.target && typeof evt.target.result === "string") {
          ownerPhotoPreview.src = evt.target.result;
          if (previewPhotoData) previewPhotoData.value = evt.target.result;
        }
      };
      reader.readAsDataURL(file);
    });
  }

  function openIntroLivePreview() {
    if (!introForm) return;
    var previewUrl = introForm.getAttribute("data-preview-url");
    if (!previewUrl) return;
    var origAction = introForm.action;
    var origTarget = introForm.target;
    introForm.action = previewUrl;
    introForm.target = "_blank";
    introForm.submit();
    introForm.action = origAction;
    introForm.target = origTarget || "";
  }

  var previewBtn1 = document.getElementById("previewIntroBtn");
  var previewBtn2 = document.getElementById("previewIntroBtnSecondary");
  if (previewBtn1) previewBtn1.addEventListener("click", openIntroLivePreview);
  if (previewBtn2) previewBtn2.addEventListener("click", openIntroLivePreview);

  // 7. Generate Private Link: Client Selection / Search Dropdown & Mode Toggle
  var genLinkForm = document.getElementById("generateLinkForm");
  var clientModeInput = document.getElementById("clientModeInput");
  var existingClientPanel = document.getElementById("existingClientPanel");
  var newClientPanel = document.getElementById("newClientPanel");
  var clientSelect = document.getElementById("client_id");
  var clientSearchInput = document.getElementById("clientSearchInput");
  var clientSearchCount = document.getElementById("clientSearchCount");
  var clientQuickList = document.getElementById("clientQuickList");
  var selectedClientSummary = document.getElementById("selectedClientSummary");
  var selectedClientName = document.getElementById("selectedClientName");
  var selectedClientMeta = document.getElementById("selectedClientMeta");
  var selectedClientHistoryLink = document.getElementById("selectedClientHistoryLink");
  var newClientNameInput = document.getElementById("client_name");
  var newClientPhoneInput = document.getElementById("phone");

  function setClientMode(mode) {
    if (!clientModeInput) return;
    clientModeInput.value = mode;
    document.querySelectorAll(".client-mode-tab").forEach(function (tab) {
      tab.classList.toggle("active", tab.getAttribute("data-client-mode") === mode);
    });
    if (existingClientPanel) existingClientPanel.classList.toggle("hidden", mode !== "existing");
    if (newClientPanel) newClientPanel.classList.toggle("hidden", mode !== "new");
    if (clientSelect) clientSelect.required = mode === "existing";
    if (newClientNameInput) newClientNameInput.required = mode === "new";
    if (newClientPhoneInput) newClientPhoneInput.required = mode === "new";
  }

  function updateSelectedClientSummary() {
    if (!clientSelect || !selectedClientSummary) return;
    var val = clientSelect.value;
    var opt = clientSelect.options[clientSelect.selectedIndex];
    if (!val || !opt) {
      selectedClientSummary.classList.add("hidden");
      if (clientQuickList) {
        clientQuickList.querySelectorAll(".client-quick-option").forEach(function (btn) {
          btn.classList.remove("selected");
        });
      }
      return;
    }

    var name = opt.getAttribute("data-name") || opt.textContent;
    var phone = opt.getAttribute("data-phone") || "";
    var extId = opt.getAttribute("data-ext-id") || "";
    var linksCnt = opt.getAttribute("data-links") || "0";

    if (selectedClientName) selectedClientName.textContent = name;
    if (selectedClientMeta) {
      var meta = "Mobile: " + phone;
      if (extId) meta += " • ID: " + extId;
      meta += " • " + linksCnt + " previous link(s) (saved details preserved)";
      selectedClientMeta.textContent = meta;
    }
    if (selectedClientHistoryLink) {
      selectedClientHistoryLink.href = "/admin/clients/" + encodeURIComponent(val);
    }
    selectedClientSummary.classList.remove("hidden");

    if (clientQuickList) {
      clientQuickList.querySelectorAll(".client-quick-option").forEach(function (btn) {
        btn.classList.toggle("selected", btn.getAttribute("data-client-id") === val);
      });
    }
  }

  function filterClientsInGenerator() {
    if (!clientSearchInput || !clientSelect) return;
    var q = clientSearchInput.value.trim().toLowerCase();
    var totalCount = 0;
    var visibleCount = 0;

    Array.prototype.forEach.call(clientSelect.options, function (opt) {
      if (!opt.value) return;
      totalCount += 1;
      var hay = (opt.getAttribute("data-search") || opt.textContent || "").toLowerCase();
      var matches = !q || hay.indexOf(q) !== -1;
      opt.hidden = !matches;
      if (matches) visibleCount += 1;
    });

    if (clientQuickList) {
      clientQuickList.querySelectorAll(".client-quick-option").forEach(function (btn) {
        var hay = (btn.getAttribute("data-search") || btn.textContent || "").toLowerCase();
        var matches = !q || hay.indexOf(q) !== -1;
        btn.classList.toggle("hidden", !matches);
      });
    }

    if (clientSearchCount) {
      clientSearchCount.textContent = q
        ? visibleCount + " of " + totalCount + " matches"
        : totalCount + " client" + (totalCount === 1 ? "" : "s");
    }
  }

  if (genLinkForm) {
    document.querySelectorAll(".client-mode-tab").forEach(function (tab) {
      tab.addEventListener("click", function () {
        if (tab.disabled) return;
        setClientMode(tab.getAttribute("data-client-mode") || "existing");
      });
    });

    if (clientSelect) {
      clientSelect.addEventListener("change", updateSelectedClientSummary);
      updateSelectedClientSummary();
    }

    if (clientQuickList && clientSelect) {
      clientQuickList.addEventListener("click", function (e) {
        var btn = e.target && e.target.closest(".client-quick-option");
        if (!btn) return;
        var cid = btn.getAttribute("data-client-id");
        if (!cid) return;
        clientSelect.value = cid;
        updateSelectedClientSummary();
      });
    }

    if (clientSearchInput) {
      clientSearchInput.addEventListener("input", filterClientsInGenerator);
    }
  }

  // 8. Client Directory instant search filter (handles 50+ saved clients)
  var directorySearchInput = document.getElementById("directorySearchInput");
  var directoryTable = document.getElementById("clientsDirectoryTable");
  var directoryCountPill = document.getElementById("directoryCountPill");
  if (directorySearchInput && directoryTable) {
    var rows = directoryTable.querySelectorAll(".client-directory-row");
    directorySearchInput.addEventListener("input", function () {
      var q = directorySearchInput.value.trim().toLowerCase();
      var matched = 0;
      rows.forEach(function (row) {
        var hay = (row.getAttribute("data-search") || "").toLowerCase();
        var show = !q || hay.indexOf(q) !== -1;
        row.style.display = show ? "" : "none";
        if (show) matched += 1;
      });
      if (directoryCountPill) {
        directoryCountPill.textContent = q
          ? matched + " of " + rows.length + " matching"
          : rows.length + " client" + (rows.length === 1 ? "" : "s");
      }
    });
  }
})();
