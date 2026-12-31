document.querySelectorAll(".password-toggle-button").forEach((button) => {
    const wrapper = button.closest(".password-input-wrap");
    const input = wrapper?.querySelector(".password-toggle-input");
    const [eyeIcon, eyeOffIcon] = button.querySelectorAll("svg");

    if (!input || !eyeIcon || !eyeOffIcon) {
        return;
    }

    button.addEventListener("click", () => {
        const showPassword = input.type === "password";
        input.type = showPassword ? "text" : "password";
        button.setAttribute("aria-label", showPassword ? "Hide password" : "Show password");
        eyeIcon.hidden = showPassword;
        eyeOffIcon.hidden = !showPassword;
        input.focus();
    });
});
