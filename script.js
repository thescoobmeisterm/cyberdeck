const menuToggle = document.querySelector(".menu-toggle");
const navLinks = document.querySelector(".nav-links");

menuToggle?.addEventListener("click", () => {
  const isOpen = navLinks.classList.toggle("open");
  menuToggle.setAttribute("aria-expanded", String(isOpen));
});

document.querySelectorAll(".nav-links a").forEach((link) => {
  link.addEventListener("click", () => {
    navLinks.classList.remove("open");
    menuToggle?.setAttribute("aria-expanded", "false");
  });
});

const bookingForm = document.querySelector(".booking-form");
bookingForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  const button = bookingForm.querySelector("button");
  button.textContent = "Request Sent — We’ll Be in Touch";
  button.disabled = true;
});
