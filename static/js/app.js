document.addEventListener("DOMContentLoaded", () => {
  // Light/dark theme: saved in this browser so it remains selected next visit.
  const themeButton = document.querySelector("[data-theme-toggle]");
  const updateThemeButton = () => {
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const icon = document.querySelector("[data-theme-icon]");
    const label = document.querySelector("[data-theme-label]");
    if (icon) icon.textContent = dark ? "☀" : "☾";
    if (label) label.textContent = dark ? "Light mode" : "Dark mode";
  };
  updateThemeButton();
  if (themeButton) {
    themeButton.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "light";
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("expense-theme", next);
      updateThemeButton();
    });
  }

  // Show/hide password controls on login and registration pages.
  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.passwordToggle);
      if (!input) return;
      const visible = input.type === "text";
      input.type = visible ? "password" : "text";
      button.textContent = visible ? "Show" : "Hide";
    });
  });

  // Keep transaction categories appropriate for the selected type.
  const kindSelect = document.getElementById("kind-select");
  const categorySelect = document.getElementById("category-select");
  if (kindSelect && categorySelect) {
    const populateCategories = () => {
      const kind = kindSelect.value;
      const options = JSON.parse(categorySelect.dataset[kind] || "[]");
      const previous = categorySelect.dataset.current;
      categorySelect.innerHTML = "";
      options.forEach((name) => {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        if (name === previous) option.selected = true;
        categorySelect.appendChild(option);
      });
      if (!options.includes(previous)) categorySelect.value = options[0];
      categorySelect.dataset.current = categorySelect.value;
    };
    kindSelect.addEventListener("change", populateCategories);
    populateCategories();
  }

  // Dashboard charts use data calculated from the signed-in user's database rows.
  const dataElement = document.getElementById("chart-data");
  if (dataElement && window.Chart) {
    const data = JSON.parse(dataElement.textContent);
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const textColor = dark ? "#aab5c8" : "#667085";
    const gridColor = dark ? "rgba(148,163,184,.14)" : "rgba(148,163,184,.20)";
    Chart.defaults.color = textColor;
    Chart.defaults.font.family = "Inter, system-ui, sans-serif";

    const moneyTooltip = (context) => "₹" + Number(context.parsed.y || 0).toLocaleString("en-IN", {maximumFractionDigits: 2});
    const commonOptions = {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: moneyTooltip } } },
      scales: {
        x: { grid: { display: false }, ticks: { color: textColor } },
        y: { beginAtZero: true, grid: { color: gridColor }, ticks: { color: textColor, callback: value => "₹" + value } }
      }
    };

    const weekly = document.getElementById("weeklyChart");
    if (weekly) new Chart(weekly, {
      type: "bar",
      data: { labels: data.weeklyLabels, datasets: [{ label: "Expenses", data: data.weeklyValues, backgroundColor: "#6478f5", borderRadius: 7, maxBarThickness: 34 }] },
      options: commonOptions
    });

    const monthly = document.getElementById("monthlyChart");
    if (monthly) new Chart(monthly, {
      type: "bar",
      data: { labels: data.monthlyLabels, datasets: [{ label: "Expenses", data: data.monthlyValues, backgroundColor: "#18a999", borderRadius: 7, maxBarThickness: 34 }] },
      options: commonOptions
    });

    const category = document.getElementById("categoryChart");
    if (category) new Chart(category, {
      type: "doughnut",
      data: { labels: data.categoryLabels.length ? data.categoryLabels : ["No expenses yet"], datasets: [{ data: data.categoryValues.length ? data.categoryValues : [1], backgroundColor: ["#6478f5", "#18a999", "#f59e0b", "#ec6b87", "#8b5cf6", "#38a3d1", "#94a3b8", "#e879f9"], borderWidth: 0, hoverOffset: 5 }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: "68%", plugins: { legend: { position: "bottom", labels: { color: textColor, usePointStyle: true, padding: 16 } }, tooltip: { callbacks: { label: context => context.label + ": ₹" + Number(context.parsed).toLocaleString("en-IN") } } } }
    });
  }
});
