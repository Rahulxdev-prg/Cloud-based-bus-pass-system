/* ============================================================================
   Cloud-Based Bus Pass System — Client Interactions & Animations
   ============================================================================ */

document.addEventListener("DOMContentLoaded", () => {
  initToasts();
  initCounters();
  initPasswordToggles();
  initPasswordStrength();
  initSidebarToggle();
  initModals();
  initFareCalculator();
  initTicketFareCalculator();
});

function initToasts() {
  const toasts = document.querySelectorAll("[data-toast]");
  toasts.forEach((toast) => {
    const closeBtn = toast.querySelector("[data-toast-close]");
    const dismiss = () => {
      toast.style.opacity = "0";
      toast.style.transform = "translateX(20px)";
      toast.style.transition = "all 220ms ease";
      setTimeout(() => toast.remove(), 220);
    };
    if (closeBtn) closeBtn.addEventListener("click", dismiss);
    setTimeout(dismiss, 5500);
  });
}

function initCounters() {
  const counters = document.querySelectorAll("[data-counter]");
  if (!counters.length) return;

  const animate = (el) => {
    const target = parseInt(el.getAttribute("data-counter"), 10) || 0;
    const suffix = el.getAttribute("data-suffix") || "";
    const duration = 700;
    const start = performance.now();

    const step = (now) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = Math.round(target * eased).toLocaleString() + suffix;
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            animate(entry.target);
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.2 }
    );
    counters.forEach((c) => observer.observe(c));
  } else {
    counters.forEach(animate);
  }
}

function initPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const inputId = btn.getAttribute("data-toggle-password");
      const input = document.getElementById(inputId);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
      btn.classList.toggle("active", isPassword);
    });
  });
}

function initPasswordStrength() {
  const pwd = document.getElementById("password");
  const fill = document.getElementById("password-strength-fill");
  const label = document.getElementById("password-strength-text");
  if (!pwd || !fill || !label) return;

  pwd.addEventListener("input", () => {
    const val = pwd.value;
    let score = 0;
    if (val.length >= 8) score += 1;
    if (/[A-Z]/.test(val)) score += 1;
    if (/[0-9]/.test(val)) score += 1;
    if (/[^A-Za-z0-9]/.test(val)) score += 1;

    const states = [
      { width: "0%", color: "#e2e8f0", text: "" },
      { width: "25%", color: "#ef4444", text: "Weak — add uppercase, numbers, or symbols" },
      { width: "50%", color: "#f59e0b", text: "Fair — getting stronger" },
      { width: "75%", color: "#3b82f6", text: "Good password" },
      { width: "100%", color: "#10b981", text: "Strong password" },
    ];
    const current = val.length === 0 ? states[0] : states[Math.max(score, 1)];
    fill.style.width = current.width;
    fill.style.backgroundColor = current.color;
    label.textContent = current.text;
  });
}

function initSidebarToggle() {
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggleBtn = document.getElementById("sidebar-toggle");
  if (!sidebar || !toggleBtn) return;

  const toggle = (forceOpen) => {
    const open = typeof forceOpen === "boolean" ? forceOpen : !sidebar.classList.contains("open");
    sidebar.classList.toggle("open", open);
    if (backdrop) backdrop.classList.toggle("open", open);
  };

  toggleBtn.addEventListener("click", () => toggle());
  if (backdrop) backdrop.addEventListener("click", () => toggle(false));
}

function initModals() {
  document.querySelectorAll("[data-open-modal]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const modalId = trigger.getAttribute("data-open-modal");
      const modal = document.getElementById(modalId);
      if (!modal) return;

      const actionUrl = trigger.getAttribute("data-action-url");
      const modalTitle = trigger.getAttribute("data-modal-title");
      const form = modal.querySelector("form");
      const titleEl = modal.querySelector("[data-modal-title-target]");
      if (form && actionUrl) form.action = actionUrl;
      if (titleEl && modalTitle) titleEl.textContent = modalTitle;

      modal.classList.add("open");
    });
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const modal = btn.closest(".modal-backdrop");
      if (modal) modal.classList.remove("open");
    });
  });

  document.querySelectorAll(".modal-backdrop").forEach((modal) => {
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.remove("open");
    });
  });
}

function initFareCalculator() {
  const routeSelect = document.getElementById("route_id");
  const durationSelect = document.getElementById("duration_months");
  const fareOutput = document.getElementById("fare-estimate");
  const discountNote = document.getElementById("fare-discount-note");
  const faresMeta = document.getElementById("route-fares-data");
  if (!routeSelect || !durationSelect || !fareOutput || !faresMeta) return;

  const routeFares = JSON.parse(faresMeta.textContent || "{}");
  const discounts = { 1: 1.0, 3: 0.95, 6: 0.9, 12: 0.85 };
  const notes = {
    1: "Standard monthly rate",
    3: "5% quarterly discount applied",
    6: "10% semester discount applied",
    12: "15% annual discount applied",
  };

  const update = () => {
    const monthly = parseFloat(routeFares[routeSelect.value] || 0);
    const months = parseInt(durationSelect.value || 1, 10);
    const total = monthly * months * (discounts[months] || 1);
    fareOutput.textContent = "₹" + total.toFixed(2);
    if (discountNote) discountNote.textContent = notes[months] || "";
  };

  routeSelect.addEventListener("change", update);
  durationSelect.addEventListener("change", update);
  update();
}

function initTicketFareCalculator() {
  const routeSelect = document.getElementById("ticket_route_id");
  const tripSelect = document.getElementById("trip_type");
  const paxInput = document.getElementById("passenger_count");
  const fareOutput = document.getElementById("ticket-fare-estimate");
  const faresMeta = document.getElementById("ticket-fares-data");
  if (!routeSelect || !tripSelect || !paxInput || !fareOutput || !faresMeta) return;

  const routeFares = JSON.parse(faresMeta.textContent || "{}");
  const multipliers = { one_way: 1.0, round_trip: 1.8, day_pass: 2.2 };

  const update = () => {
    const monthly = parseFloat(routeFares[routeSelect.value] || 0);
    const single = Math.round((monthly / 25) * 100) / 100;
    const mult = multipliers[tripSelect.value] || 1.0;
    const pax = Math.min(5, Math.max(1, parseInt(paxInput.value || 1, 10)));
    const unit = Math.round(single * mult * 100) / 100;
    fareOutput.textContent = "₹" + (unit * pax).toFixed(2);
  };

  routeSelect.addEventListener("change", update);
  tripSelect.addEventListener("change", update);
  paxInput.addEventListener("input", update);
  update();
}
