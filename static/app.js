/* Delivery Company Operations Console — Full Route Visibility, Outcomes & Reviews */

const STATUS_COLORS = {
  NEXT_STOP: "#f59e0b",
  DELIVERED: "#10b981",
  FAILED_ATTEMPT: "#ef4444",
  OUT_FOR_DELIVERY: "#3b82f6",
  SORTED: "#3b82f6",
  MANIFESTED: "#64748b",
};

const state = {
  routes: [],
  activeRouteId: null,
  activeTelemetry: null,
  qrTargetParcel: null,
  qrExpectedPayload: null,
};

const el = {
  routeSelect: document.getElementById("route-select"),
  btnOptimize: document.getElementById("btn-optimize"),
  btnDispatch: document.getElementById("btn-dispatch"),
  btnDelay: document.getElementById("btn-delay"),
  btnRefresh: document.getElementById("btn-refresh"),
  kpiStatus: document.getElementById("kpi-status"),
  kpiDistance: document.getElementById("kpi-distance"),
  kpiSavings: document.getElementById("kpi-savings"),
  kpiOutcomes: document.getElementById("kpi-outcomes"),
  kpiReviews: document.getElementById("kpi-reviews"),
  stopCountBadge: document.getElementById("stop-count-badge"),
  stopsList: document.getElementById("stops-list"),
  outcomesPanel: document.getElementById("outcomes-panel"),
  toastBanner: document.getElementById("toast-banner"),
  // QR Modal
  qrModal: document.getElementById("qr-modal"),
  qrModalSubtitle: document.getElementById("qr-modal-subtitle"),
  qrModalImg: document.getElementById("qr-modal-img"),
  qrModalCode: document.getElementById("qr-modal-code"),
  qrScanInput: document.getElementById("qr-scan-input"),
  qrNoteInput: document.getElementById("qr-note-input"),
  qrErrorBox: document.getElementById("qr-error-box"),
  qrVerifyForm: document.getElementById("qr-verify-form"),
  btnSimMatchQr: document.getElementById("btn-sim-match-qr"),
  btnSimWrongQr: document.getElementById("btn-sim-wrong-qr"),
};

const map = L.map("map").setView([-29.1183, 26.2249], 12);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);

const mapLayers = L.layerGroup().addTo(map);

function showToast(message, isError = false) {
  el.toastBanner.textContent = message;
  el.toastBanner.className = isError ? "toast error" : "toast";
  window.clearTimeout(showToast._timer);
  showToast._timer = window.setTimeout(() => {
    el.toastBanner.className = "toast hidden";
  }, 4500);
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function formatTime(isoString) {
  if (!isoString) return "—";
  return new Date(isoString).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatEtaWindow(earliest, latest) {
  if (!earliest || !latest) return "Pending optimization";
  return `${formatTime(earliest)} – ${formatTime(latest)}`;
}

async function apiFetch(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

function openModal(modalEl) {
  modalEl.classList.remove("hidden");
}

function closeModal(modalEl) {
  modalEl.classList.add("hidden");
}

document.addEventListener("click", (event) => {
  const closeTarget = event.target.closest("[data-close]");
  if (!closeTarget) return;
  const targetEl = document.getElementById(closeTarget.dataset.close);
  if (targetEl) closeModal(targetEl);
});

function renderMap(telemetry) {
  mapLayers.clearLayers();
  const { route, ordered_parcels: parcels } = telemetry;

  const depotCoords = [route.depot_lat, route.depot_lon];
  const depotIcon = L.divIcon({
    className: "custom-pin",
    html: '<div class="pin-depot">HUB</div>',
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });

  L.marker(depotCoords, { icon: depotIcon })
    .bindPopup(
      `<strong>${escapeHtml(route.depot_name)}</strong><br/>` +
      `Code: ${escapeHtml(route.code)}<br/>` +
      `Driver: ${escapeHtml(route.driver_name || "Unassigned")}`
    )
    .addTo(mapLayers);

  const pathCoords = [depotCoords];
  parcels.forEach((parcel, idx) => {
    const seq = parcel.stop_sequence || idx + 1;
    const coords = [parcel.delivery_lat, parcel.delivery_lon];
    pathCoords.push(coords);

    const color = STATUS_COLORS[parcel.status] || "#3b82f6";
    const stopIcon = L.divIcon({
      className: "custom-pin",
      html: `<div class="pin-circle" style="background:${color}">${seq}</div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });

    const reviewLine = parcel.review
      ? `<br/>Review: ${parcel.review.star_rating}/5 (${escapeHtml(parcel.review.condition_rating)})`
      : "";
    L.marker(coords, { icon: stopIcon })
      .bindPopup(
        `<strong>Stop #${seq}: ${escapeHtml(parcel.external_ref)}</strong><br/>` +
        `${escapeHtml(parcel.recipient_name)}<br/>` +
        `${escapeHtml(parcel.address_line)}, ${escapeHtml(parcel.suburb)}<br/>` +
        `Status: ${escapeHtml(parcel.status)}<br/>` +
        `ETA: ${formatEtaWindow(parcel.eta_earliest, parcel.eta_latest)}` +
        reviewLine
      )
      .addTo(mapLayers);
  });

  if (pathCoords.length > 1) {
    L.polyline(pathCoords, {
      color: "#38bdf8",
      weight: 4,
      opacity: 0.85,
      dashArray: route.optimized_at ? null : "6 6",
    }).addTo(mapLayers);
  }

  const bounds = L.latLngBounds(pathCoords);
  map.fitBounds(bounds, { padding: [36, 36] });
}

function renderKpis(telemetry) {
  const { route } = telemetry;
  el.kpiStatus.textContent = `${route.status} · +${route.delay_minutes.toFixed(0)}m delay`;

  if (route.unoptimized_distance_km != null && route.optimized_distance_km != null) {
    el.kpiDistance.textContent =
      `${route.unoptimized_distance_km.toFixed(2)} km → ${route.optimized_distance_km.toFixed(2)} km`;
  } else {
    el.kpiDistance.textContent = "Pending optimization";
  }

  if (telemetry.distance_saved_km != null && route.estimated_minutes_saved != null) {
    el.kpiSavings.textContent =
      `${telemetry.distance_saved_km.toFixed(2)} km / ${route.estimated_minutes_saved.toFixed(1)} min`;
  } else {
    el.kpiSavings.textContent = "—";
  }

  el.kpiOutcomes.textContent =
    `${telemetry.completed_stops} ok · ${telemetry.failed_stops} failed · ${telemetry.remaining_stops} left`;

  el.kpiReviews.textContent =
    `${telemetry.reviewed_count} reviewed · ${telemetry.flagged_issue_count} flagged`;

  el.btnOptimize.disabled =
    route.status === "IN_PROGRESS" || route.status === "COMPLETED";
  el.btnDispatch.disabled =
    route.status === "IN_PROGRESS" || route.status === "COMPLETED";
  el.btnDelay.disabled = route.status === "COMPLETED";
}

function renderStopsList(telemetry) {
  const parcels = telemetry.ordered_parcels;
  el.stopCountBadge.textContent = `${parcels.length} stops`;

  if (!parcels.length) {
    el.stopsList.innerHTML = '<p class="empty-state">This route has no parcels.</p>';
    return;
  }

  el.stopsList.innerHTML = parcels
    .map((parcel, idx) => {
      const seq = parcel.stop_sequence || idx + 1;
      const isNext = parcel.status === "NEXT_STOP";
      const itemCount = (parcel.items || []).reduce((acc, it) => acc + it.quantity, 0);
      const trackHref = `/track/${encodeURIComponent(parcel.tracking_token)}`;

      let extraNote = "";
      if (parcel.status === "FAILED_ATTEMPT" && parcel.failure_reason) {
        extraNote = `<div class="stop-meta"><span>Failure reason: ${escapeHtml(parcel.failure_reason)}</span></div>`;
      } else if (parcel.review) {
        extraNote = `<div class="stop-meta"><span>Review: ${parcel.review.star_rating}/5 · ${escapeHtml(parcel.review.condition_rating)} · ${parcel.review.all_items_present ? "All items OK" : "Missing item flagged"}</span></div>`;
      }

      return `
        <article class="stop-item ${isNext ? "is-next" : ""}">
          <div class="stop-row">
            <span class="stop-title">#${seq} · ${escapeHtml(parcel.external_ref)} (${escapeHtml(parcel.suburb)})</span>
            <span class="status-badge status-${escapeHtml(parcel.status)}">${escapeHtml(parcel.status)}</span>
          </div>
          <div class="stop-meta">
            <span>${escapeHtml(parcel.recipient_name)} — ${escapeHtml(parcel.address_line)} (${itemCount} items)</span>
            <span>ETA: ${formatEtaWindow(parcel.eta_earliest, parcel.eta_latest)}</span>
          </div>
          ${extraNote}
          <div class="stop-actions">
            <a class="btn btn-secondary btn-xs" href="${trackHref}" target="_blank" rel="noopener">
              Customer Page
            </a>
            ${
              isNext
                ? `<button class="btn btn-success btn-xs" data-action="qr-deliver" data-id="${escapeHtml(parcel.id)}">Scan QR &amp; Deliver</button>
                   <button class="btn btn-danger btn-xs" data-action="fail" data-id="${escapeHtml(parcel.id)}">Failed Attempt</button>`
                : ""
            }
          </div>
        </article>
      `;
    })
    .join("");
}

function renderOutcomesPanel(telemetry) {
  const finished = telemetry.ordered_parcels.filter(
    (p) => p.status === "DELIVERED" || p.status === "FAILED_ATTEMPT"
  );

  if (!finished.length) {
    el.outcomesPanel.innerHTML =
      '<p class="empty-state">No completed or failed stops yet. Scan a package QR on NEXT_STOP to record outcomes.</p>';
    return;
  }

  el.outcomesPanel.innerHTML = finished
    .map((parcel) => {
      const hasIssue =
        parcel.status === "FAILED_ATTEMPT" ||
        (parcel.review &&
          (!parcel.review.all_items_present || parcel.review.condition_rating !== "INTACT"));

      let bodyHtml = "";
      if (parcel.status === "FAILED_ATTEMPT") {
        bodyHtml = `<div class="stop-meta"><span>Failed at ${formatTime(parcel.delivered_at)} · Reason: ${escapeHtml(parcel.failure_reason || "Unspecified")}</span></div>`;
      } else if (parcel.review) {
        const missingItems = (parcel.items || []).filter((it) => it.verified_present === false);
        const missingText = missingItems.length
          ? `<br/><strong>Missing:</strong> ${missingItems.map((m) => escapeHtml(m.name)).join(", ")}`
          : "";
        bodyHtml = `
          <div class="stop-meta">
            <span>QR verified ${formatTime(parcel.qr_verified_at)} · Condition: <strong>${escapeHtml(parcel.review.condition_rating)}</strong> · ${parcel.review.star_rating}/5 stars</span>
          </div>
          <div class="stop-meta">
            <span>${parcel.review.all_items_present ? "All ordered items confirmed present" : "Missing item(s) reported"}${missingText}</span>
          </div>
          ${parcel.review.comment ? `<div class="stop-meta"><em>"${escapeHtml(parcel.review.comment)}"</em></div>` : ""}
        `;
      } else {
        bodyHtml = `<div class="stop-meta"><span>Delivered at ${formatTime(parcel.delivered_at)} (QR verified) · Awaiting customer arrival review</span></div>`;
      }

      return `
        <article class="outcome-card ${hasIssue ? "issue-alert" : ""}">
          <div class="stop-row">
            <span class="stop-title">#${parcel.stop_sequence} · ${escapeHtml(parcel.external_ref)} — ${escapeHtml(parcel.recipient_name)}</span>
            <span class="status-badge status-${escapeHtml(parcel.status)}">${escapeHtml(parcel.status)}</span>
          </div>
          ${bodyHtml}
        </article>
      `;
    })
    .join("");
}

async function openQrScanModal(parcelId) {
  const parcels = state.activeTelemetry?.ordered_parcels || [];
  const parcel = parcels.find((p) => p.id === parcelId);
  if (!parcel) return;

  try {
    const qrData = await apiFetch(`/api/v1/parcels/${parcelId}/qr`);
    state.qrTargetParcel = parcel;
    state.qrExpectedPayload = qrData.qr_payload;

    el.qrModalSubtitle.textContent =
      `Stop #${parcel.stop_sequence} · ${parcel.external_ref} (${parcel.recipient_name})`;
    el.qrModalImg.src = `/api/v1/parcels/${parcelId}/qr.svg`;
    el.qrModalCode.textContent = qrData.qr_payload;
    el.qrScanInput.value = "";
    el.qrNoteInput.value = "";
    el.qrErrorBox.classList.add("hidden");
    openModal(el.qrModal);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function loadTelemetry(routeId) {
  const telemetry = await apiFetch(`/api/v1/routes/${routeId}/telemetry`);
  state.activeTelemetry = telemetry;
  renderKpis(telemetry);
  renderStopsList(telemetry);
  renderOutcomesPanel(telemetry);
  renderMap(telemetry);
}

async function loadRoutes() {
  const routes = await apiFetch("/api/v1/routes");
  state.routes = routes;

  if (!routes.length) {
    el.routeSelect.innerHTML = '<option value="">No routes available</option>';
    return;
  }

  el.routeSelect.innerHTML = routes
    .map(
      (r) =>
        `<option value="${escapeHtml(r.id)}">${escapeHtml(r.code)} (${escapeHtml(r.status)})</option>`
    )
    .join("");

  const targetId =
    state.activeRouteId && routes.some((r) => r.id === state.activeRouteId)
      ? state.activeRouteId
      : routes[0].id;
  state.activeRouteId = targetId;
  el.routeSelect.value = targetId;
  await loadTelemetry(targetId);
}

el.routeSelect.addEventListener("change", async (event) => {
  state.activeRouteId = event.target.value;
  if (state.activeRouteId) {
    await loadTelemetry(state.activeRouteId);
  }
});

el.btnOptimize.addEventListener("click", async () => {
  if (!state.activeRouteId) return;
  try {
    const res = await apiFetch(`/api/v1/routes/${state.activeRouteId}/optimize`, {
      method: "POST",
    });
    showToast(
      `Optimized ${res.code}: saved ${res.distance_saved_km.toFixed(2)} km (${res.estimated_minutes_saved.toFixed(1)} min)`
    );
    await loadRoutes();
  } catch (err) {
    showToast(err.message, true);
  }
});

el.btnDispatch.addEventListener("click", async () => {
  if (!state.activeRouteId) return;
  try {
    const res = await apiFetch(`/api/v1/routes/${state.activeRouteId}/dispatch`, {
      method: "POST",
    });
    showToast(`Dispatched ${res.code} — stop #1 promoted to NEXT_STOP.`);
    await loadRoutes();
  } catch (err) {
    showToast(err.message, true);
  }
});

el.btnDelay.addEventListener("click", async () => {
  if (!state.activeRouteId) return;
  try {
    const res = await apiFetch(`/api/v1/routes/${state.activeRouteId}/delay`, {
      method: "POST",
      body: JSON.stringify({
        delay_minutes: 10,
        actor: "driver",
        reason: "Urban traffic congestion",
      }),
    });
    showToast(`Reported +10m delay (total ${res.total_delay_minutes.toFixed(0)}m). ETAs shifted.`);
    await loadTelemetry(state.activeRouteId);
  } catch (err) {
    showToast(err.message, true);
  }
});

el.btnRefresh.addEventListener("click", async () => {
  if (state.activeRouteId) {
    await loadTelemetry(state.activeRouteId);
    showToast("Company telemetry refreshed.");
  }
});

el.stopsList.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;

  const action = button.dataset.action;
  const parcelId = button.dataset.id;
  if (!parcelId) return;

  if (action === "qr-deliver") {
    await openQrScanModal(parcelId);
    return;
  }

  if (action === "fail") {
    try {
      const res = await apiFetch(`/api/v1/parcels/${parcelId}/transition`, {
        method: "POST",
        body: JSON.stringify({
          target_status: "FAILED_ATTEMPT",
          actor: "driver",
          failure_reason: "Recipient unavailable",
        }),
      });
      const nextMsg = res.promoted_next_parcel
        ? ` Next stop promoted: ${res.promoted_next_parcel.external_ref}.`
        : " All route stops completed!";
      showToast(`Stop marked FAILED_ATTEMPT.${nextMsg}`);
      await loadRoutes();
    } catch (err) {
      showToast(err.message, true);
    }
  }
});

el.btnSimMatchQr.addEventListener("click", () => {
  if (state.qrExpectedPayload) {
    el.qrScanInput.value = state.qrExpectedPayload;
    el.qrErrorBox.classList.add("hidden");
  }
});

el.btnSimWrongQr.addEventListener("click", async () => {
  const parcels = state.activeTelemetry?.ordered_parcels || [];
  const other = parcels.find((p) => p.id !== state.qrTargetParcel?.id);
  if (!other) {
    el.qrScanInput.value = "lm:v1:00000000-0000-0000-0000-000000000000:wrong-secret";
    return;
  }
  try {
    const otherQr = await apiFetch(`/api/v1/parcels/${other.id}/qr`);
    el.qrScanInput.value = otherQr.qr_payload;
  } catch {
    el.qrScanInput.value = "lm:v1:00000000-0000-0000-0000-000000000000:wrong-secret";
  }
});

el.qrVerifyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.qrTargetParcel) return;
  el.qrErrorBox.classList.add("hidden");

  try {
    const res = await apiFetch(`/api/v1/parcels/${state.qrTargetParcel.id}/verify-qr`, {
      method: "POST",
      body: JSON.stringify({
        qr_payload: el.qrScanInput.value.trim(),
        actor: "driver",
        note: el.qrNoteInput.value.trim() || null,
      }),
    });
    closeModal(el.qrModal);
    const nextMsg = res.promoted_next_parcel
      ? ` Next stop promoted: ${res.promoted_next_parcel.external_ref}.`
      : " All route stops completed!";
    showToast(`QR verified! ${res.parcel.external_ref} delivered.${nextMsg}`);
    await loadRoutes();
  } catch (err) {
    el.qrErrorBox.textContent = err.message;
    el.qrErrorBox.classList.remove("hidden");
  }
});

loadRoutes().catch((err) => showToast(err.message, true));
