(() => {
  "use strict";

  const colors = ["#176b4a", "#d86f3f", "#5578b8"];
  const chart = (id, labels, datasets, type = "line") => {
    const canvas = document.getElementById(id);
    if (canvas && window.VLChart) {
      window.VLChart.draw(canvas, { labels, datasets, type });
    }
  };

  const labelTime = (value) => new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });

  async function refreshMetrics() {
    const status = document.getElementById("metrics-status");
    try {
      const response = await fetch("/admin/metrics", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const metrics = await response.json();
      const timeLabels = metrics.throughput.map((item) => labelTime(item.bucket));
      chart("throughput-chart", timeLabels, [{
        data: metrics.throughput.map((item) => item.succeeded), color: colors[0],
      }]);

      const queues = Object.keys(metrics.queue_depth);
      chart("depth-chart", queues.map((name) => name.replaceAll("_", " ")), [
        { data: queues.map((name) => metrics.queue_depth[name].pending), color: colors[0] },
        { data: queues.map((name) => metrics.queue_depth[name].running), color: colors[2] },
        { data: queues.map((name) => metrics.queue_depth[name].deferred), color: colors[1] },
      ], "bar");
      chart("outcome-chart", ["Succeeded", "Failed"], [{
        data: [metrics.outcomes.succeeded, metrics.outcomes.failed], color: colors[0],
      }], "bar");
      chart("tokens-chart", metrics.token_spend.map((item) => labelTime(item.bucket)), [{
        data: metrics.token_spend.map((item) => item.output_tokens), color: colors[1],
      }]);
      status.textContent = "Updated just now";
    } catch (error) {
      status.textContent = `Metrics unavailable: ${error.message}`;
    }
  }

  function setupLogs() {
    const button = document.getElementById("toggle-logs");
    const output = document.getElementById("log-output");
    if (!button || !output) return;
    let source = null;

    const toggle = () => {
      if (source) {
        source.close();
        source = null;
        button.textContent = "Open log stream";
        return false;
      }
      output.hidden = false;
      output.textContent = "Connecting to worker logs…\n";
      source = new EventSource("/admin/logs");
      source.onmessage = (event) => {
        output.textContent += `${event.data}\n`;
        output.scrollTop = output.scrollHeight;
      };
      source.addEventListener("notice", (event) => {
        output.textContent += `[notice] ${event.data}\n`;
      });
      source.onerror = () => {
        output.textContent += "[notice] log stream disconnected\n";
        source.close();
        source = null;
        button.textContent = "Open log stream";
      };
      button.textContent = "Close log stream";
      return true;
    };

    button.addEventListener("click", toggle);
    document.addEventListener("click", (event) => {
      const observe = event.target.closest("[data-open-worker-logs]");
      if (!observe) return;
      document.querySelector(".logs-panel")?.scrollIntoView({ behavior: "smooth" });
      if (!source) toggle();
    });
  }

  function preserveOpenJobDetails() {
    let openQueues = [];
    document.addEventListener("htmx:beforeSwap", (event) => {
      if (event.detail.target?.id !== "queue-panel") return;
      openQueues = Array.from(document.querySelectorAll("[data-job-details][open]"))
        .map((details) => details.dataset.jobDetails);
    });
    document.addEventListener("htmx:afterSwap", (event) => {
      if (event.detail.target?.id !== "queue-panel") return;
      document.querySelectorAll("[data-job-details]").forEach((details) => {
        details.open = openQueues.includes(details.dataset.jobDetails);
      });
    });
  }

  window.addEventListener("DOMContentLoaded", () => {
    refreshMetrics();
    setupLogs();
    preserveOpenJobDetails();
  });
  window.addEventListener("resize", refreshMetrics);
  window.setInterval(refreshMetrics, 15000);
})();
