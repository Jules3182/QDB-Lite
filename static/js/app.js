const byId = (id) => document.getElementById(id);

function metadata(quote) {
  return [quote.year, quote.source].filter(Boolean).join(" · ");
}

function renderDaily(quote) {
  byId("daily-quote").textContent = `“${quote.text}”`;
  byId("daily-author").textContent = `— ${quote.author}${metadata(quote) ? ` · ${metadata(quote)}` : ""}`;
}

function renderQuotes(quotes) {
  const list = byId("quote-list");
  list.replaceChildren();
  byId("empty-state").hidden = quotes.length !== 0;
  for (const quote of quotes) {
    const article = document.createElement("article");
    article.className = "quote-card";
    const body = document.createElement("p");
    body.className = "quote-text";
    body.textContent = `“${quote.text}”`;
    const author = document.createElement("p");
    author.className = "quote-author";
    author.textContent = `— ${quote.author}`;
    const extra = document.createElement("p");
    extra.className = "quote-meta";
    extra.textContent = metadata(quote);
    article.append(body, author, extra);
    list.append(article);
  }
}

async function load() {
  const [todayResponse, listResponse] = await Promise.all([
    fetch("/api/quotes/today"),
    fetch("/api/quotes?limit=3"),
  ]);
  if (todayResponse.ok) renderDaily(await todayResponse.json());
  else byId("daily-quote").textContent = "Your quote collection starts here.";
  if (listResponse.ok) renderQuotes(await listResponse.json());
}

byId("random-button").addEventListener("click", async (event) => {
  const hero = byId("quote");
  const button = event.currentTarget;
  if (button.disabled) return;
  button.disabled = true;
  hero.classList.add("is-fading");
  await new Promise((resolve) => window.setTimeout(resolve, 260));
  try {
    const response = await fetch("/api/quotes/random");
    if (response.ok) renderDaily(await response.json());
    else byId("daily-quote").textContent = "No quotes available yet.";
  } catch (_) {
    byId("daily-quote").textContent = "Could not fetch a quote.";
  } finally {
    requestAnimationFrame(() => hero.classList.remove("is-fading"));
    window.setTimeout(() => { button.disabled = false; }, 300);
  }
});

load().catch(() => { byId("daily-quote").textContent = "Could not connect to QDB-Lite."; });
