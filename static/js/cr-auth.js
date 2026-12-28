(() => {
  const trigger = document.getElementById("cr-admin-trigger");
  const modal = document.getElementById("cr-login-modal");
  const backdrop = document.getElementById("cr-login-backdrop");
  const closeBtn = document.getElementById("cr-login-close");
  const form = document.getElementById("cr-login-form");
  const passwordInput = document.getElementById("cr-password-input");
  const errorBox = document.getElementById("cr-login-error");

  const isAdmin = document.body.dataset.isAdmin === "true";

  function openModal() {
    errorBox.classList.add("hidden");
    passwordInput.value = "";
    modal.classList.remove("hidden");
    setTimeout(() => passwordInput.focus(), 50);
  }

  function closeModal() {
    modal.classList.add("hidden");
  }

  if (trigger) {
    trigger.addEventListener("click", () => {
      if (isAdmin) {
        window.location.href = "/admin";
      } else {
        openModal();
      }
    });
  }

  [backdrop, closeBtn].forEach((el) => {
    if (el) el.addEventListener("click", closeModal);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal && !modal.classList.contains("hidden")) {
      closeModal();
    }
  });

  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errorBox.classList.add("hidden");
      try {
        const res = await fetch("/api/admin/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: passwordInput.value }),
        });
        const data = await res.json();
        if (!res.ok) {
          errorBox.textContent = data.error || "Invalid admin password.";
          errorBox.classList.remove("hidden");
          return;
        }
        window.location.href = "/admin";
      } catch (err) {
        errorBox.textContent = "Network error while signing in.";
        errorBox.classList.remove("hidden");
      }
    });
  }
})();
