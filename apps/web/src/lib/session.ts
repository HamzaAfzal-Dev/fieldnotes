import type { Writable } from 'svelte/store';
import type { User } from './api.ts';
export type Session = Writable<User>;
export const SESSION = Symbol('fieldnotes-session');
