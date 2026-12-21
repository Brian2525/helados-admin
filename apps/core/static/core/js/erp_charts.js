(function (window, document) {
  "use strict";

  const PALETTE = {
    primary: "#0f766e",
    primaryHover: "#115e59",
    primaryFill: "rgba(15, 118, 110, 0.14)",
    grid: "#e2e8f0",
    tick: "#475569",
    tooltipBg: "#0f172a",
    white: "#ffffff",
  };

  const mxnFormatter = new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  const mxnAxisFormatter = new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });

  function formatCurrency(value, currency) {
    const amount = Number(value);
    if (!Number.isFinite(amount)) return "";
    if (currency === "MXN") {
      return mxnFormatter.format(amount) + " MXN";
    }
    return String(amount);
  }

  function formatAxisTick(value, currency) {
    const amount = Number(value);
    if (!Number.isFinite(amount)) return "";
    if (currency !== "MXN") return String(amount);
    if (Math.abs(amount) >= 10000) {
      const k = amount / 1000;
      const decimals = Number.isInteger(k) ? 0 : 1;
      return "$" + k.toFixed(decimals) + "k";
    }
    return mxnAxisFormatter.format(amount);
  }

  function truncateLabel(label, maxLength) {
    const text = String(label || "");
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength - 1) + "…";
  }

  function readConfig(scriptId) {
    if (!scriptId) return null;
    const node = document.getElementById(scriptId);
    if (!node) return null;
    try {
      return JSON.parse(node.textContent || "null");
    } catch (_) {
      return null;
    }
  }

  function buildDataset(type, config) {
    const values = Array.isArray(config.values) ? config.values : [];
    const base = {
      label: config.datasetLabel || "Ventas",
      data: values,
    };

    if (type === "line") {
      return Object.assign(base, {
        borderColor: PALETTE.primary,
        backgroundColor: PALETTE.primaryFill,
        borderWidth: 2.5,
        fill: true,
        tension: 0.25,
        pointRadius: values.length <= 1 ? 4 : 3,
        pointHoverRadius: 5,
        pointHitRadius: 14,
        pointBackgroundColor: PALETTE.primary,
        pointBorderColor: PALETTE.white,
        pointBorderWidth: 1.5,
      });
    }

    return Object.assign(base, {
      backgroundColor: PALETTE.primary,
      hoverBackgroundColor: PALETTE.primaryHover,
      borderRadius: 6,
      borderSkipped: false,
      maxBarThickness: 44,
    });
  }

  function buildOptions(type, config) {
    const currency = config.currency || "MXN";
    const labels = Array.isArray(config.labels) ? config.labels : [];
    const maxLabelLength = Number(config.maxLabelLength) || (type === "bar" ? 14 : 8);

    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 250 },
      interaction: {
        mode: "index",
        intersect: false,
      },
      plugins: {
        legend: {
          display: false,
        },
        tooltip: {
          backgroundColor: PALETTE.tooltipBg,
          titleColor: PALETTE.white,
          bodyColor: PALETTE.white,
          padding: 10,
          cornerRadius: 8,
          displayColors: false,
          callbacks: {
            title: function (items) {
              if (!items || !items.length) return "";
              const index = items[0].dataIndex;
              return labels[index] !== undefined ? String(labels[index]) : items[0].label;
            },
            label: function (context) {
              const raw = context.parsed && typeof context.parsed.y === "number"
                ? context.parsed.y
                : context.raw;
              return formatCurrency(raw, currency);
            },
          },
        },
      },
      scales: {
        x: {
          grid: {
            display: false,
          },
          ticks: {
            color: PALETTE.tick,
            font: { size: 11 },
            autoSkip: true,
            maxRotation: type === "bar" ? 35 : 0,
            minRotation: 0,
            callback: function (value) {
              const rawLabel = this.getLabelForValue ? this.getLabelForValue(value) : labels[value];
              return truncateLabel(rawLabel, maxLabelLength);
            },
          },
        },
        y: {
          beginAtZero: true,
          border: {
            display: false,
          },
          grid: {
            color: PALETTE.grid,
          },
          ticks: {
            color: PALETTE.tick,
            font: { size: 11 },
            maxTicksLimit: 5,
            callback: function (value) {
              return formatAxisTick(value, currency);
            },
          },
        },
      },
    };
  }

  function destroyCanvas(canvas) {
    if (!window.Chart || !canvas) return;
    const existing = window.Chart.getChart(canvas);
    if (existing) {
      existing.destroy();
    }
  }

  function mount(canvas, config) {
    if (!window.Chart || !canvas || !config) return null;
    const type = config.type === "line" ? "line" : "bar";
    const labels = Array.isArray(config.labels) ? config.labels : [];
    if (!labels.length) return null;

    destroyCanvas(canvas);

    return new window.Chart(canvas, {
      type: type,
      data: {
        labels: labels,
        datasets: [buildDataset(type, config)],
      },
      options: buildOptions(type, config),
    });
  }

  function destroyAll(root) {
    const scope = root || document;
    const canvases = scope.querySelectorAll("canvas[data-erp-chart]");
    canvases.forEach(destroyCanvas);
  }

  function mountAll(root) {
    if (!window.Chart) return [];
    const scope = root || document;
    const canvases = scope.querySelectorAll("canvas[data-erp-chart]");
    const instances = [];

    canvases.forEach(function (canvas) {
      const config = readConfig(canvas.getAttribute("data-chart-config"));
      if (!config || config.has_data === false) return;
      const instance = mount(canvas, config);
      if (instance) instances.push(instance);
    });

    return instances;
  }

  window.ERPCharts = {
    mount: mount,
    mountAll: mountAll,
    destroyAll: destroyAll,
    formatCurrency: formatCurrency,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      mountAll(document);
    });
  } else {
    mountAll(document);
  }
})(window, document);
