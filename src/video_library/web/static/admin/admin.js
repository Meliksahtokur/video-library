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

  function setupAgentSelection() {
    const panel = document.getElementById("agents-panel");
    if (!panel) return;
    const catalogNode = panel.querySelector("[data-agent-catalog]");
    const agent = panel.querySelector("[data-agent-select]");
    const model = panel.querySelector("[data-model-select]");
    const effort = panel.querySelector("[data-effort-select]");
    if (!catalogNode || !agent || !model || !effort) return;
    let catalog;
    try { catalog = JSON.parse(catalogNode.textContent); } catch (_) { return; }
    const populate = (select, values, selected) => {
      select.replaceChildren(...values.map((value) => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = value;
        option.selected = value === selected;
        return option;
      }));
    };
    const sync = () => {
      const spec = catalog[agent.value];
      if (!spec) return;
      populate(model, spec.models, spec.models.includes(model.value) ? model.value : spec.default_model);
      populate(effort, spec.reasoning_efforts, spec.reasoning_efforts.includes(effort.value) ? effort.value : spec.default_reasoning_effort);
    };
    agent.addEventListener("change", sync);
    sync();
  }

  function setupExpandableSurfaces() {
    let returnFocus = null;

    const setExpanded = (surface, expanded, trigger = null) => {
      if (!surface) return;
      if (expanded) {
        document.querySelectorAll("[data-expandable].is-expanded").forEach((other) => {
          if (other !== surface) setExpanded(other, false);
        });
        returnFocus = trigger || surface.querySelector("[data-expand-toggle]");
      }
      surface.classList.toggle("is-expanded", expanded);
      const label = surface.dataset.expandLabel || "surface";
      const button = surface.querySelector("[data-expand-toggle]");
      if (button) {
        button.textContent = expanded ? "Restore" : "Expand";
        button.setAttribute("aria-label", `${expanded ? "Restore" : "Expand"} ${label}`);
        button.setAttribute("aria-pressed", String(expanded));
      }
      document.body.classList.toggle(
        "has-expanded-surface",
        Boolean(document.querySelector("[data-expandable].is-expanded")),
      );
      window.setTimeout(() => window.dispatchEvent(new Event("resize")), 0);
      if (!expanded && returnFocus?.isConnected) returnFocus.focus();
    };

    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-expand-toggle]");
      if (!button) return;
      const surface = button.closest("[data-expandable]");
      setExpanded(surface, !surface.classList.contains("is-expanded"), button);
    });
    document.addEventListener("dblclick", (event) => {
      if (event.target.closest("button, a, input, textarea, select, summary, form")) return;
      const surface = event.target.closest("[data-expandable]");
      if (surface) setExpanded(surface, !surface.classList.contains("is-expanded"));
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      const surface = document.querySelector("[data-expandable].is-expanded");
      if (surface) setExpanded(surface, false);
    });
  }

  function setupQueueInspection() {
    let inspectionState = new Map();

    const queuePanel = () => document.getElementById("queue-panel");
    const isInspecting = () => Boolean(document.querySelector("[data-job-details][open]"));
    const updatePausedIndicator = () => {
      const indicator = document.querySelector("[data-refresh-paused]");
      if (indicator) indicator.hidden = !isInspecting();
    };
    const rememberInspection = () => {
      inspectionState = new Map(Array.from(document.querySelectorAll("[data-job-details]")).map(
        (details) => {
          const table = details.querySelector(".job-table-wrap");
          return [details.dataset.jobDetails, {
            open: details.open,
            expanded: details.classList.contains("is-expanded"),
            scrollLeft: table?.scrollLeft || 0,
            scrollTop: table?.scrollTop || 0,
          }];
        },
      ));
    };
    const restoreInspection = () => {
      document.querySelectorAll("[data-job-details]").forEach((details) => {
        const state = inspectionState.get(details.dataset.jobDetails);
        if (!state) return;
        details.open = state.open;
        details.classList.toggle("is-expanded", state.expanded);
        const label = details.dataset.expandLabel || "surface";
        const button = details.querySelector("[data-expand-toggle]");
        if (button) {
          button.textContent = state.expanded ? "Restore" : "Expand";
          button.setAttribute(
            "aria-label",
            `${state.expanded ? "Restore" : "Expand"} ${label}`,
          );
          button.setAttribute("aria-pressed", String(state.expanded));
        }
        const table = details.querySelector(".job-table-wrap");
        if (table) {
          table.scrollLeft = state.scrollLeft;
          table.scrollTop = state.scrollTop;
        }
      });
      document.body.classList.toggle(
        "has-expanded-surface",
        Boolean(document.querySelector("[data-expandable].is-expanded")),
      );
      updatePausedIndicator();
    };

    document.addEventListener("htmx:beforeRequest", (event) => {
      const panel = queuePanel();
      if (event.detail.elt !== panel || !isInspecting()) return;
      if (panel.dataset.allowInspectionRefresh === "true") {
        delete panel.dataset.allowInspectionRefresh;
        return;
      }
      event.preventDefault();
      updatePausedIndicator();
    });
    document.addEventListener("htmx:beforeSwap", (event) => {
      if (event.detail.target?.id !== "queue-panel") return;
      rememberInspection();
    });
    document.addEventListener("htmx:afterSwap", (event) => {
      if (event.detail.target?.id !== "queue-panel") return;
      restoreInspection();
    });
    document.addEventListener("toggle", (event) => {
      if (!event.target.matches?.("[data-job-details]")) return;
      updatePausedIndicator();
      if (!isInspecting()) window.htmx?.trigger(queuePanel(), "queueRefresh");
    }, true);
    document.addEventListener("click", (event) => {
      if (!event.target.closest("[data-refresh-queue]")) return;
      const panel = queuePanel();
      if (!panel) return;
      panel.dataset.allowInspectionRefresh = "true";
      rememberInspection();
      window.htmx?.trigger(panel, "queueRefresh");
    });
    updatePausedIndicator();
  }

  window.addEventListener("DOMContentLoaded", () => {
    refreshMetrics();
    setupLogs();
    setupAgentSelection();
    setupExpandableSurfaces();
    setupQueueInspection();
  });
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target?.id === "agents-panel") setupAgentSelection();
  });
  window.addEventListener("resize", refreshMetrics);
  window.setInterval(refreshMetrics, 15000);
})();
