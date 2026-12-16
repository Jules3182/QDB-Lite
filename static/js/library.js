const PAGE_SIZE = 50;
let offset = 0;
let loadedCount = 0;

function renderQuotes(quotes) {
  const list = document.getElementById("quote-list");
  for (const quote of quotes) {
    const card = document.createElement("article");
    card.className = "quote-card";
    const text = document.createElement("p");
    text.className = "quote-text";
    text.textContent = `“${quote.text}”`;
    const author = document.createElement("p");
    author.className = "quote-author";
    author.textContent = `— ${quote.author}`;
    const metadata = document.createElement("p");
    metadata.className = "quote-meta";
    metadata.textContent = [quote.year, quote.source].filter(Boolean).join(" · ");
    card.append(text, author, metadata);
    list.append(card);
  }
  loadedCount += quotes.length;
  offset += quotes.length;
  document.getElementById("count").textContent = `${loadedCount}${quotes.length === PAGE_SIZE ? "+" : ""} ${loadedCount === 1 ? "quote" : "quotes"}`;
  document.getElementById("empty-state").hidden = loadedCount !== 0;
  document.getElementById("load-more").hidden = quotes.length < PAGE_SIZE;
}

async function loadMore() {
  const button = document.getElementById("load-more");
  button.disabled = true;
  button.textContent = "Load more quotes";
  try {
    const response = await fetch(`/api/quotes?limit=${PAGE_SIZE}&offset=${offset}`);
    if (!response.ok) throw new Error("Could not load quotes.");
    renderQuotes(await response.json());
  } catch (error) {
    button.hidden = false;
    button.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

document.getElementById("load-more").addEventListener("click", loadMore);
loadMore();
