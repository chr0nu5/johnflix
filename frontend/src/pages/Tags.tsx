import { TaxonomyPage } from "./Genres";

export default function Tags() {
  return (
    <TaxonomyPage titleKey="tagsPage.title" endpoint="/tags/" queryParam="tag" />
  );
}
