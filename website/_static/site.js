const controls = document.querySelector("#replay-controls");
if (controls) {
  const panels = document.querySelectorAll("#replay-panels > article");
  function showPosition() {
    const selected = controls.querySelector("input:checked").value;
    for (const panel of panels) {
      panel.hidden = panel.id !== selected;
    }
  }
  controls.addEventListener("change", showPosition);
  showPosition();
  controls.hidden = false;
}

const filter = document.querySelector("#archive-filter");
if (filter) {
  const entries = document.querySelectorAll("#archive-list li");
  const count = document.querySelector("#archive-count");
  filter.hidden = false;
  filter.querySelector("input").addEventListener("input", (event) => {
    const query = event.target.value.trim().toLowerCase();
    let visible = 0;
    for (const entry of entries) {
      entry.hidden = !entry.textContent.toLowerCase().includes(query);
      if (!entry.hidden) visible++;
    }
    count.textContent = `${visible} documents`;
  });
}
