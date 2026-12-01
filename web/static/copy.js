// "Copy" buttons: data-copy holds the id of the field whose text to copy.
document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", () => {
        const field = document.getElementById(button.dataset.copy);
        const label = button.textContent;
        const done = (text) => {
            button.textContent = text;
            setTimeout(() => { button.textContent = label; }, 1800);
        };

        navigator.clipboard.writeText(field.value)
            .then(() => done("Copied"))
            .catch(() => {
                // Clipboard blocked: show the text selected so it can be copied by hand.
                window.prompt("Copy this:", field.value);
            });
    });
});
