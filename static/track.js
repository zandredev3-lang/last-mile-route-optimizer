/* Isolated Customer Tracking Portal — displays ONLY this recipient's own parcel */

const customerState = {
  token: null,
  lastStatus: null,
  pollTimer: null,
  autoOpenedReview: false,
};

const cel = {
  form: document.getElementById("customer-track-form"),
  tokenInput: document.getElementById("customer-token-input"),
  content: document.getElementById("customer-content"),
  toast: document.getElementById("customer-toast"),
  reviewModal: document.getElementById("review-modal"),
  reviewModalSubtitle: document.getElementById("review-modal-subtitle"),
  reviewItemsList: document.getElementById("review-items-list"),
  reviewCondition: document.getElementById("review-condition"),
  reviewStars: document.getElementById("review-stars"),
  reviewComment: document.getElementById("review-comment"),
  reviewErrorBox: document.getElementById("review-error-box"),
  reviewForm: document.getElementById("review-form"),
};

function showCustomerToast(message, isError = false) {
  cel.toast.textContent = message;
  cel.toast.className = isError ? "toast error" : "toast";
  window.clearTimeout(showCustomerToast._timer);
  showCustomerToast._timer = window.setTimeout(() => {
    cel.toast.className = "toast hidden";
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
  if (!earliest || !latest) return "Pending route optimization";
  return `${formatTime(earliest)} – ${formatTime(latest)}`;
}

async function fetchJson(url, options = {}) {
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

document.addEventListener("click", (event) => {
  const closeTarget = event.target.closest("[data-close]");
  if (!closeTarget) return;
  const targetEl = document.getElementById(closeTarget.dataset.close);
  if (targetEl) targetEl.classList.add("hidden");
});

function openReviewModal(view) {
  cel.reviewModalSubtitle.textContent =
    `Order ${view.external_ref} (${view.suburb}) — Inspect package condition & verify every item.`;
  cel.reviewCondition.value = "INTACT";
  cel.reviewStars.value = "5";
  cel.reviewComment.value = "";
  cel.reviewErrorBox.classList.add("hidden");

  if (!view.items || !view.items.length) {
    cel.reviewItemsList.innerHTML =
      '<p class="empty-state">No item manifest attached to this package.</p>';
  } else {
    cel.reviewItemsList.innerHTML = view.items
      .map(
        (item) => `
          <div class="review-check-item">
            <label>
              <input type="checkbox" name="item_check" value="${escapeHtml(item.id)}" checked />
              <span><strong>${escapeHtml(item.name)}</strong> (${escapeHtml(item.sku)})</span>
            </label>
            <span class="item-tag item-tag-qty">Qty ${item.quantity}</span>
          </div>
        `
      )
      .join("");
  }

  cel.reviewModal.classList.remove("hidden");
}

function renderCustomerView(view) {
  const queueText =
    view.status === "DELIVERED"
      ? "Delivered"
      : view.status === "FAILED_ATTEMPT"
      ? "Attempted"
      : view.stops_away === 0
      ? "You are NEXT!"
      : `${view.stops_away} stop(s) ahead of you`;

  const itemsHtml = (view.items || []).length
    ? `<ul class="item-list">
        ${view.items
          .map((item) => {
            let tag = `<span class="item-tag item-tag-qty">Qty ${item.quantity}</span>`;
            if (item.verified_present === true) {
              tag = `<span class="item-tag item-tag-ok">Qty ${item.quantity} · Confirmed</span>`;
            } else if (item.verified_present === false) {
              tag = `<span class="item-tag item-tag-miss">Qty ${item.quantity} · Missing</span>`;
            }
            return `<li class="item-row"><span>${escapeHtml(item.name)} <small>(${escapeHtml(item.sku)})</small></span>${tag}</li>`;
          })
          .join("")}
      </ul>`
    : '<p class="empty-state">No item details attached to this order.</p>';

  let reviewHtml = "";
  if (view.review_available) {
    reviewHtml = `
      <div class="review-banner">
        <span>Your package has been delivered! Check your items and rate arrival condition.</span>
        <button id="btn-customer-open-review" class="btn btn-primary btn-xs" type="button">
          Open Review Window
        </button>
      </div>
    `;
  } else if (view.review) {
    reviewHtml = `
      <div class="review-summary">
        <strong>Your Arrival Review:</strong> ${escapeHtml(view.review.condition_rating)} ·
        ${view.review.star_rating}/5 stars ·
        ${view.review.all_items_present ? "All items confirmed present" : "Missing item(s) reported"}
        ${view.review.comment ? `<br/><em>"${escapeHtml(view.review.comment)}"</em>` : ""}
      </div>
    `;
  }

  const eventsHtml = view.events
    .map(
      (ev) =>
        `<li><strong>${escapeHtml(ev.status)}</strong> at ${formatTime(ev.occurred_at)}` +
        `${ev.note ? ` — ${escapeHtml(ev.note)}` : ""}</li>`
    )
    .join("");

  cel.content.innerHTML = `
    <div class="panel-header">
      <h2>Package ${escapeHtml(view.external_ref)} · ${escapeHtml(view.suburb)}</h2>
      <span class="status-badge status-${escapeHtml(view.status)}">${escapeHtml(view.status)}</span>
    </div>

    <div class="customer-hero">
      <div class="customer-metrics">
        <div class="kpi-card">
          <span class="kpi-label">Your Number in Queue</span>
          <strong class="kpi-value">#${view.queue_number} of ${view.total_stops_on_route}</strong>
        </div>
        <div class="kpi-card kpi-highlight">
          <span class="kpi-label">Where Driver Is Headed</span>
          <strong class="kpi-value">${escapeHtml(view.approximate_driver_progress)}</strong>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Your Estimated Arrival</span>
          <strong class="kpi-value">${formatEtaWindow(view.eta_earliest, view.eta_latest)}</strong>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Queue Status</span>
          <strong class="kpi-value">${escapeHtml(queueText)}</strong>
        </div>
      </div>

      <div class="customer-qr-panel">
        <div class="track-qr-box">
          <img src="${escapeHtml(view.qr_svg_url)}" alt="Your Package QR Code" />
          <span class="track-qr-caption">Handoff QR</span>
        </div>
        <p class="qr-hint">
          ${
            view.qr_verified
              ? `Verified by driver scan at ${formatTime(view.qr_verified_at)}.`
              : "Driver scans this QR code on arrival to verify this package is yours."
          }
        </p>
      </div>
    </div>

    ${reviewHtml}

    <div class="items-box">
      <div class="track-field">
        <span>Everything Ordered in Your Package</span>
      </div>
      ${itemsHtml}
    </div>

    <div class="items-box">
      <div class="track-field">
        <span>Delivery Event Timeline</span>
        <ul class="event-list">${eventsHtml}</ul>
      </div>
    </div>
  `;

  const openBtn = document.getElementById("btn-customer-open-review");
  if (openBtn) {
    openBtn.addEventListener("click", () => openReviewModal(view));
  }
}

async function loadPackage(token, { fromPoll = false } = {}) {
  try {
    const view = await fetchJson(`/api/v1/track/${encodeURIComponent(token)}`);
    customerState.token = token;
    cel.tokenInput.value = token;
    renderCustomerView(view);

    const becameDelivered =
      customerState.lastStatus !== null &&
      customerState.lastStatus !== "DELIVERED" &&
      view.status === "DELIVERED";

    if (view.review_available && (!fromPoll || becameDelivered) && !customerState.autoOpenedReview) {
      customerState.autoOpenedReview = true;
      openReviewModal(view);
    }

    customerState.lastStatus = view.status;

    // Auto-poll while package is still active so customer sees live queue & review pop-up
    window.clearInterval(customerState.pollTimer);
    if (view.status !== "DELIVERED" && view.status !== "FAILED_ATTEMPT") {
      customerState.pollTimer = window.setInterval(() => {
        loadPackage(token, { fromPoll: true });
      }, 5000);
    }
  } catch (err) {
    if (!fromPoll) {
      showCustomerToast(err.message, true);
    }
  }
}

cel.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const token = cel.tokenInput.value.trim();
  if (!token) return;
  customerState.autoOpenedReview = false;
  customerState.lastStatus = null;
  window.history.replaceState({}, "", `/track/${encodeURIComponent(token)}`);
  await loadPackage(token);
});

cel.reviewForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!customerState.token) return;
  cel.reviewErrorBox.classList.add("hidden");

  const checkboxes = Array.from(
    cel.reviewItemsList.querySelectorAll('input[name="item_check"]')
  );
  const itemChecks = checkboxes.map((cb) => ({
    item_id: cb.value,
    verified_present: cb.checked,
  }));

  try {
    const updatedView = await fetchJson(
      `/api/v1/track/${encodeURIComponent(customerState.token)}/review`,
      {
        method: "POST",
        body: JSON.stringify({
          condition_rating: cel.reviewCondition.value,
          star_rating: Number(cel.reviewStars.value),
          item_checks: itemChecks,
          comment: cel.reviewComment.value.trim() || null,
        }),
      }
    );
    cel.reviewModal.classList.add("hidden");
    renderCustomerView(updatedView);
    showCustomerToast("Thank you! Your arrival review and ordered item checklist were saved.");
  } catch (err) {
    cel.reviewErrorBox.textContent = err.message;
    cel.reviewErrorBox.classList.remove("hidden");
  }
});

function resolveInitialToken() {
  const pathParts = window.location.pathname.split("/").filter(Boolean);
  if (pathParts.length >= 2 && pathParts[0] === "track") {
    return decodeURIComponent(pathParts[1]);
  }
  const params = new URLSearchParams(window.location.search);
  return params.get("token");
}

const initialToken = resolveInitialToken();
if (initialToken) {
  loadPackage(initialToken);
}
