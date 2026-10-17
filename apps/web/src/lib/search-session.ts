export const SEARCH = Symbol('search-draft');
export type SearchDraft = {
  query: string;
  mode: 'keyword' | 'semantic' | 'hybrid';
  type: 'all' | 'source' | 'note';
  collection: string;
  tag: string;
};
export function emptySearch(): SearchDraft {
  return { mode: 'keyword', query: '', type: 'all', collection: '', tag: '' };
}
