const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat("en-IN");
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const cities = byId("city");

function drawBars(id, rows, field, format, signed = false) {
  const maximum = signed ? 100 : Math.max(...rows.map(row => row[field]), 1);
  byId(id).replaceChildren(...rows.map(row => {
    const line = document.createElement("div");
    line.className = "row";
    const label = document.createElement("span");
    label.textContent = row.time_band;
    const track = document.createElement("span");
    track.className = signed ? "track signed" : "track";
    track.setAttribute("aria-hidden", "true");
    const bar = document.createElement("i");
    const value = row[field];
    const width = Math.abs(value) / maximum * (signed ? 50 : 100);
    bar.style.width = width + "%";
    bar.style.left = (signed ? 50 - (value < 0 ? width : 0) : 0) + "%";
    if (value < 0) bar.className = "loss";
    track.append(bar);
    const reading = document.createElement("span");
    reading.className = "value";
    reading.textContent = format.format(value);
    line.append(label, track, reading);
    return line;
  }));
}

async function loadPreview() {
  const response = await fetch("city-economics.csv");
  if (!response.ok) throw new Error("Dataset request failed");
  // These published aggregates have plain city names and unquoted numeric fields.
  const [header, ...lines] = (await response.text()).trim().split(/\r?\n/);
  const fields = header.split(",");
  const rows = lines.map(line => Object.fromEntries(line.split(",").map((value, index) => [
    fields[index], index < 2 ? value : Number(value)
  ])));
  const names = [...new Set(rows.map(row => row.city))].filter(name => name !== "All Cities").sort();
  cities.append(...names.map(name => new Option(name)));
  function render() {
    const scope = ["Day", "Night"].map(band =>
      rows.find(row => row.city === cities.value && row.time_band === band));
    const total = scope[0].orders + scope[1].orders;
    byId("orders").textContent = number.format(total);
    byId("share").textContent = (100 * scope[1].orders / total).toFixed(1) + "%";
    byId("margin").textContent = rupees.format(scope[1].contribution_margin);
    drawBars("contribution", scope, "cm_per_order", rupees, true);
    drawBars("volume", scope, "orders", number);
    byId("status").textContent = "Showing " + cities.value + " · published study results";
  }
  render();
  cities.addEventListener("change", render);
  cities.disabled = false;
  byId("overview").hidden = false;
}

loadPreview().catch(() => {
  byId("status").textContent = "The results could not load. Reload the page or open the PDF report.";
});
