export const SEARCH = Symbol('search-draft');
export type SearchDraft = {
  query: string;
  type: 'all' | 'source' | 'note';
  collection: string;
  tag: string;
};
export function emptySearch(): SearchDraft {
  return { query: '', type: 'all', collection: '', tag: '' };
}
