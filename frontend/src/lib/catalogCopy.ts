/** The discovery API also serves legacy clients and returns English labels.
 * Translate its generated captions only. Titles and user playlists stay intact. */
const labels: Record<string, string> = {
  "TV Show": "Séries",
  Courses: "Cursos",
  Anime: "Animes",
  Action: "Ação",
  "Action & Adventure": "Ação e aventura",
  Adventure: "Aventura",
  Animation: "Animação",
  Comedy: "Comédia",
  Crime: "Crime",
  Documentary: "Documentário",
  Family: "Família",
  Fantasy: "Fantasia",
  History: "História",
  Horror: "Terror",
  Kids: "Infantil",
  Music: "Música",
  Mystery: "Mistério",
  "Science Fiction": "Ficção científica",
  "Sci-Fi & Fantasy": "Ficção científica e fantasia",
  Thriller: "Suspense",
  "TV Movie": "Filme para TV",
  War: "Guerra",
  "War & Politics": "Guerra e política",
  Western: "Faroeste",
  "Newly added": "Novidade",
  "Trending now": "Em alta",
  "Because you liked similar titles": "Parecido com o que você curtiu",
  "Because similar viewers liked it": "Popular entre quem tem gosto parecido",
  "Matches your favorite genres": "Dos seus gêneros favoritos",
  "Because it's similar to what you're watching":
    "Parecido com o que você está vendo",
  "New and aligned with your taste": "Novidade com a sua cara",
  "Recently popular": "Em alta",
  "Uncharted pick": "Uma descoberta",
  "From the vault": "Do fundo do acervo",
  "Hidden gems": "Joias escondidas",
  "In the library for ages · still unseen":
    "No acervo há tempos · você ainda não viu",
};
export function catalogCopy(label: string, locale: string) {
  if (!locale.startsWith("pt")) return label;
  if (Object.prototype.hasOwnProperty.call(labels, label)) return labels[label];
  return label
    .replace(/^From the (\d{4})s$/, "Década de $1")
    .replace(/^From (\d{4}) · still unseen$/, "De $1 · você ainda não viu")
    .replace(/^Tonight: /, "Hoje tem ")
    .replace(/^Tonight's genre: /, "Gênero da noite · ")
    .replace(/^Unexplored: /, "Para descobrir · ")
    .replace(/^Collection: /, "Mostra · ")
    .replace(/^Rated ([0-9.]+) · rarely watched$/, "Nota $1 · pouco visto");
}
