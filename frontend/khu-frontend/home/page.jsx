// Draws the home page with the app's own components, so it looks the same before and after the app loads (docs/HOME_PAGE.md).
import { renderToString } from "react-dom/server";
import App from "../src/App";
import WaitScreen from "../src/components/WaitScreen";
import { setPageData } from "../src/api";

const HOME = /<!--home-->[\s\S]*?<!--\/home-->/;
const FIRST_DATA = /<!--first-data-->(?:<script[\s\S]*?<\/script>)?/;

function fill(shell, inside, json) {
  if (!HOME.test(shell) || !FIRST_DATA.test(shell)) throw new Error("index.html has lost its home or first-data mark");
  return shell
    .replace(HOME, () => `<!--home--><div class="first-paint">${inside}</div><!--/home-->`)
    .replace(FIRST_DATA, () => `<!--first-data-->${json}`);
}

/** index.html with the home screen drawn from `first` (see gather.js), and the same data for the app to open with. */
export function homePage(shell, first) {
  setPageData(first);
  try {
    const drawn = renderToString(<App />);
    if (!drawn.includes('class="hm"') || !drawn.includes("<h1")) throw new Error("the home screen was not drawn");
    // "<" is the only character that could end the block early (</script>).
    const json = JSON.stringify(first).replace(/</g, "\\u003c");
    return fill(shell, drawn, `<script type="application/json" id="first-data">${json}</script>`);
  } finally {
    setPageData(null);
  }
}

/** index.html with a heading, a short text and links to every page: when there are no scores to draw. */
export function plainPage(shell) {
  return fill(shell, renderToString(<WaitScreen quiet />), "");
}
