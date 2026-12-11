// Keep Year From / Year To from crossing each other: disabling the
// out-of-range options (rather than just validating on submit) also
// stops the browser's scroll-wheel-on-a-select behavior from landing on
// an invalid year.
const yearFromSelect = document.getElementById("year-from-select");
const yearToSelect = document.getElementById("year-to-select");

function constrainYearRange() {
    const fromValue = yearFromSelect.value;
    const toValue = yearToSelect.value;

    for (const option of yearToSelect.options) {
        if (!option.value) continue;
        option.disabled = fromValue !== "" && option.value < fromValue;
    }

    for (const option of yearFromSelect.options) {
        if (!option.value) continue;
        option.disabled = toValue !== "" && option.value > toValue;
    }
}

yearFromSelect.addEventListener("change", constrainYearRange);
yearToSelect.addEventListener("change", constrainYearRange);

// When a make is picked, fetch the models we've seen for it and fill in
// the model dropdown.
document.getElementById("make-select").addEventListener("change", function () {
    const make = this.value;
    const modelSelect = document.getElementById("model-select");

    modelSelect.innerHTML = '<option value="">Any model</option>';

    if (!make) {
        return;
    }

    fetch(`/api/models/${encodeURIComponent(make)}`)
        .then((response) => response.json())
        .then((models) => {
            models.forEach((model) => {
                const option = document.createElement("option");
                option.value = model;
                option.textContent = model;
                modelSelect.appendChild(option);
            });
        });
});

// Watchlist "Edit": each item has a hidden form under it. The Edit button
// shows it, Cancel hides it again (and puts the fields back how they were).
document.querySelectorAll(".watchlist li").forEach((item) => {
    const toggle = item.querySelector(".watch-edit-toggle");
    const form = item.querySelector(".watch-edit");
    if (!toggle || !form) return;

    const fromSelect = form.querySelector(".edit-year-from");
    const toSelect = form.querySelector(".edit-year-to");
    const modelSelect = form.querySelector(".edit-model");
    let modelsLoaded = false;

    function constrain() {
        for (const option of toSelect.options) {
            if (option.value) option.disabled = fromSelect.value !== "" && option.value < fromSelect.value;
        }
        for (const option of fromSelect.options) {
            if (option.value) option.disabled = toSelect.value !== "" && option.value > toSelect.value;
        }
    }

    function loadModels() {
        if (modelsLoaded) return;
        modelsLoaded = true;
        const current = modelSelect.value;
        fetch(`/api/models/${encodeURIComponent(form.dataset.make)}`)
            .then((response) => response.json())
            .then((models) => {
                models.forEach((model) => {
                    if (model === current) return;
                    const option = document.createElement("option");
                    option.value = model;
                    option.textContent = model;
                    modelSelect.appendChild(option);
                });
            })
            .catch(() => { modelsLoaded = false; });
    }

    function setOpen(open) {
        form.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        toggle.textContent = open ? "Close" : "Edit";
        if (open) {
            constrain();
            loadModels();
            fromSelect.focus();
        }
    }

    toggle.addEventListener("click", () => setOpen(form.hidden));
    form.querySelector(".watch-cancel").addEventListener("click", () => {
        form.reset();
        setOpen(false);
        toggle.focus();
    });
    fromSelect.addEventListener("change", constrain);
    toSelect.addEventListener("change", constrain);
});
