/* Socio Estratégico — herramientas editoriales, sin dependencias ni almacenamiento. */
(function () {
  "use strict";
  const validCount = n => Number.isInteger(n) && n >= 0 && n <= 100000000;
  const validPercent = n => Number.isFinite(n) && n >= 0 && n <= 100;
  function market(v) {
    if (!validCount(v.universe) || ![v.fit, v.reachable, v.qualified].every(validPercent)) {
      throw new Error("Introduce un número entero de establecimientos y porcentajes entre 0 y 100.");
    }
    const fit = v.universe * v.fit / 100;
    const reachable = fit * v.reachable / 100;
    return { fit, reachable, qualified: reachable * v.qualified / 100 };
  }
  function referral(v) {
    if (![v.leads, v.qualified, v.proposals, v.sales].every(validCount)) {
      throw new Error("Introduce cantidades enteras no negativas.");
    }
    if (v.qualified > v.leads || v.proposals > v.qualified || v.sales > v.proposals) {
      throw new Error("Cada etapa debe ser igual o menor que la anterior; utiliza una sola cohorte.");
    }
    const pct = (n, d) => d === 0 ? null : 100 * n / d;
    return { qualified: pct(v.qualified, v.leads), proposals: pct(v.proposals, v.qualified),
      sales: pct(v.sales, v.proposals), total: pct(v.sales, v.leads) };
  }
  const integerFormat = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 0 });
  const percentFormat = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 1 });
  function init(root) {
    const form = root.querySelector("form");
    const status = root.querySelector("[data-status]");
    const outputs = root.querySelectorAll("[data-result]");
    if (!form || !status || !outputs.length) return;
    const inputs = Array.from(form.querySelectorAll("[data-field]"));
    const model = root.dataset.tool === "market" ? market : referral;
    function render() {
      try {
        if (inputs.some(input => input.value.trim() === "" || !input.validity.valid)) {
          throw new Error("Revisa los campos: todos deben contener valores válidos dentro del rango indicado.");
        }
        const values = Object.fromEntries(inputs.map(input => [input.dataset.field, Number(input.value)]));
        const result = model(values);
        outputs.forEach(output => {
          const n = result[output.dataset.result];
          output.textContent = n == null ? "—" : root.dataset.tool === "market"
            ? integerFormat.format(n) : percentFormat.format(n) + "%";
        });
        status.textContent = root.dataset.tool === "market"
          ? "Escenario calculado. Los volúmenes son estimaciones, no ventas garantizadas."
          : "Conversiones calculadas. Un guion indica que no existe denominador.";
        status.classList.remove("insight-error");
      } catch (error) {
        outputs.forEach(output => { output.textContent = "—"; });
        status.textContent = error.message;
        status.classList.add("insight-error");
      }
    }
    // El formulario sigue siendo semántico; la validación propia ofrece un mensaje accesible.
    form.noValidate = true;
    form.addEventListener("submit", event => { event.preventDefault(); render(); });
    form.addEventListener("input", render);
  }
  if (typeof module === "object" && module.exports) module.exports = { market, referral };
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded",
      () => document.querySelectorAll("[data-tool]").forEach(init));
    else document.querySelectorAll("[data-tool]").forEach(init);
  }
})();
