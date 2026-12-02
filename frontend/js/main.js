// Tiny hash router: #/ (list), #/new (create), #/rfq/:id (details).
import { mountCreate } from "./views/create.js";
import { mountDetails } from "./views/details.js";
import { mountList } from "./views/list.js";

const app = document.getElementById("app");
let cleanup = () => {};

function route() {
  cleanup();
  const hash = location.hash.replace(/^#/, "") || "/";
  const detail = hash.match(/^\/rfq\/(.+)$/);
  app.innerHTML = "";
  let nav = "list";
  if (hash === "/new") { cleanup = mountCreate(app); nav = "new"; }
  else if (detail) cleanup = mountDetails(app, decodeURIComponent(detail[1]));
  else cleanup = mountList(app);
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === nav && a.classList.contains("nav-link")));
  window.scrollTo(0, 0);
}

window.addEventListener("hashchange", route);
route();
