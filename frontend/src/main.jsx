import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { loader } from '@monaco-editor/react';
import * as monaco from 'monaco-editor';
import EditorWorker from 'monaco-editor/editor/editor.worker?worker';
import JsonWorker from 'monaco-editor/language/json/json.worker?worker';
import CssWorker from 'monaco-editor/language/css/css.worker?worker';
import HtmlWorker from 'monaco-editor/language/html/html.worker?worker';
import TsWorker from 'monaco-editor/language/typescript/ts.worker?worker';
import './index.css';
import App from './App.jsx';
import { BrandingProvider } from './context/BrandingContext.jsx';
import ErrorBoundary from './components/Common/ErrorBoundary.jsx';

// Polyfill crypto.randomUUID for insecure HTTP environments (e.g. LAN access http://<IP>:8000)
if (typeof window !== 'undefined') {
  const _redactErr = (raw) => String(raw || '')
    .replace(/(token|password|secret|key|utr|account_no|ifsc)=[^\s&]+/gi, '$1=***')
    .replace(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/g, '***')
    .slice(0, 240);
  window.addEventListener('error', (ev) => {
    if (ev?.message) console.error('[UI_ERROR]', _redactErr(ev.message));
  });
  window.addEventListener('unhandledrejection', (ev) => {
    const msg = ev?.reason?.message || String(ev?.reason || '');
    if (msg && msg !== 'AbortError') console.error('[UI_REJECTION]', _redactErr(msg));
  });
}

if (typeof window !== 'undefined') {
  if (!window.crypto) {
    window.crypto = {};
  }
  if (typeof window.crypto.randomUUID !== 'function') {
    window.crypto.randomUUID = function () {
      return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
        (+c ^ ((window.crypto?.getRandomValues ? window.crypto.getRandomValues(new Uint8Array(1))[0] : Math.floor(Math.random() * 256)) & (15 >> (+c / 4)))).toString(16)
      );
    };
  }
}

// Disable voice dictation input APIs while preserving window.speechSynthesis for hall announcements
if (typeof window !== 'undefined') {
  try {
    window.SpeechRecognition = undefined;
    window.webkitSpeechRecognition = undefined;
  } catch { /* ignore */ }
}

// Initialize default theme: Daylight White ('light')
let initialTheme = 'light';
try {
  if (typeof window !== 'undefined') {
    initialTheme = localStorage.getItem('uai_theme') || 'light';
  }
} catch {
  initialTheme = 'light';
}
if (typeof document !== 'undefined') {
  document.body.classList.remove('theme-dark', 'theme-light', 'theme-contrast');
  document.body.classList.add(`theme-${initialTheme}`);
  document.documentElement.setAttribute('data-theme', initialTheme);
}

// Bundle Monaco + its web workers locally (the exam network has no CDN access).
self.MonacoEnvironment = {
  getWorker(_, label) {
    if (label === 'json') return new JsonWorker();
    if (label === 'css' || label === 'scss' || label === 'less') return new CssWorker();
    if (label === 'html' || label === 'handlebars' || label === 'razor') return new HtmlWorker();
    if (label === 'typescript' || label === 'javascript') return new TsWorker();
    return new EditorWorker();
  },
};
loader.config({ monaco });

// Configure offline TypeScript/JavaScript/React IntelliSense in Monaco 0.57.0
if (monaco.typescript) {
  const compilerOptions = {
    target: monaco.typescript.ScriptTarget.ES2020 ?? monaco.typescript.ScriptTarget.ESNext,
    lib: ['es2020', 'dom', 'dom.iterable'],
    module: monaco.typescript.ModuleKind.CommonJS ?? monaco.typescript.ModuleKind.ESNext,
    moduleResolution: monaco.typescript.ModuleResolutionKind.NodeJs,
    jsx: monaco.typescript.JsxEmit.ReactJSX,
    allowJs: true,
    allowNonTsExtensions: true,
    esModuleInterop: true,
  };

  const nodeAmbientDts = `
declare var process: {
  argv: string[];
  env: Record<string, string | undefined>;
  cwd(): string;
  exit(code?: number): never;
  nextTick(cb: (...args: unknown[]) => void, ...args: unknown[]): void;
  stdin: { read(): Buffer | string | null; on(event: string, listener: (...args: unknown[]) => void): unknown; setEncoding(enc: string): unknown; resume(): void; };
  stdout: { write(chunk: string | Uint8Array): boolean; };
  stderr: { write(chunk: string | Uint8Array): boolean; };
  platform: string;
  version: string;
  versions: Record<string, string>;
  hrtime: { bigint(): bigint; (time?: [number, number]): [number, number]; };
};
declare var __dirname: string;
declare var __filename: string;
declare var global: typeof globalThis;
declare var module: { exports: unknown; id: string; filename: string; loaded: boolean; };
declare var exports: Record<string, unknown>;
declare function require(id: string): any;
declare function setImmediate(cb: (...args: unknown[]) => void, ...args: unknown[]): unknown;
declare function clearImmediate(id: unknown): void;
interface Buffer extends Uint8Array {
  toString(encoding?: string, start?: number, end?: number): string;
  write(str: string, offset?: number, length?: number, encoding?: string): number;
  equals(other: Uint8Array): boolean;
  copy(target: Uint8Array, targetStart?: number, sourceStart?: number, sourceEnd?: number): number;
  subarray(start?: number, end?: number): Buffer;
}
declare var Buffer: {
  new (size: number): Buffer;
  from(value: string | ArrayLike<number> | ArrayBuffer, encoding?: string): Buffer;
  alloc(size: number, fill?: string | number | Uint8Array, encoding?: string): Buffer;
  allocUnsafe(size: number): Buffer;
  concat(list: readonly Uint8Array[], totalLength?: number): Buffer;
  isBuffer(obj: unknown): obj is Buffer;
  byteLength(str: string, encoding?: string): number;
};
declare module 'fs' {
  export function readFileSync(path: string, encoding?: string | { encoding?: string }): any;
  export function writeFileSync(path: string, data: string | Uint8Array, encoding?: string): void;
  export function appendFileSync(path: string, data: string | Uint8Array): void;
  export function existsSync(path: string): boolean;
  export function mkdirSync(path: string, opts?: { recursive?: boolean }): void;
  export function readdirSync(path: string): string[];
  export function statSync(path: string): { isFile(): boolean; isDirectory(): boolean; size: number; };
  export function unlinkSync(path: string): void;
  export function renameSync(oldPath: string, newPath: string): void;
  export function readFile(path: string, encodingOrCb: any, cb?: any): void;
  export function writeFile(path: string, data: any, encodingOrCb: any, cb?: any): void;
  export const promises: typeof import('fs/promises');
}
declare module 'fs/promises' {
  export function readFile(path: string, encoding?: string): Promise<any>;
  export function writeFile(path: string, data: string | Uint8Array, encoding?: string): Promise<void>;
  export function readdir(path: string): Promise<string[]>;
  export function mkdir(path: string, opts?: { recursive?: boolean }): Promise<void>;
  export function stat(path: string): Promise<{ isFile(): boolean; isDirectory(): boolean; size: number; }>;
  export function unlink(path: string): Promise<void>;
}
declare module 'path' {
  export function join(...paths: string[]): string;
  export function resolve(...paths: string[]): string;
  export function dirname(p: string): string;
  export function basename(p: string, ext?: string): string;
  export function extname(p: string): string;
  export function normalize(p: string): string;
  export function isAbsolute(p: string): boolean;
  export function relative(from: string, to: string): string;
  export const sep: string;
}
declare module 'http' {
  export function createServer(handler?: (req: any, res: any) => void): any;
  export function request(url: any, options?: any, cb?: any): any;
  export function get(url: any, options?: any, cb?: any): any;
}
declare module 'https' {
  export function createServer(options: any, handler?: (req: any, res: any) => void): any;
  export function request(url: any, options?: any, cb?: any): any;
  export function get(url: any, options?: any, cb?: any): any;
}
declare module 'os' {
  export function platform(): string;
  export function arch(): string;
  export function cpus(): any[];
  export function totalmem(): number;
  export function freemem(): number;
  export function homedir(): string;
  export function tmpdir(): string;
  export function hostname(): string;
  export const EOL: string;
}
declare module 'crypto' {
  export function createHash(algo: string): { update(data: string | Uint8Array): any; digest(enc?: string): any; };
  export function createHmac(algo: string, key: string | Uint8Array): { update(data: string | Uint8Array): any; digest(enc?: string): any; };
  export function randomBytes(size: number): Buffer;
  export function randomUUID(): string;
  export function timingSafeEqual(a: Uint8Array, b: Uint8Array): boolean;
}
declare module 'util' {
  export function promisify(fn: any): any;
  export function format(...args: any[]): string;
  export function inspect(obj: any, opts?: any): string;
}
declare module 'events' {
  export class EventEmitter {
    on(event: string, listener: (...args: any[]) => void): this;
    once(event: string, listener: (...args: any[]) => void): this;
    off(event: string, listener: (...args: any[]) => void): this;
    emit(event: string, ...args: any[]): boolean;
  }
}
declare module 'stream' {
  export class Readable { pipe(dest: any): any; on(ev: string, fn: any): any; }
  export class Writable { write(chunk: any): boolean; end(): void; }
  export class Transform extends Readable { write(chunk: any): boolean; end(): void; }
}
declare module 'url' {
  export { URL, URLSearchParams };
  export function fileURLToPath(url: string): string;
  export function pathToFileURL(path: string): URL;
}
declare module 'child_process' {
  export function exec(cmd: string, cb?: any): any;
  export function execSync(cmd: string, opts?: any): any;
  export function spawn(cmd: string, args?: string[], opts?: any): any;
  export function spawnSync(cmd: string, args?: string[], opts?: any): any;
}
declare module 'readline' {
  export function createInterface(opts: { input: any; output?: any; crlfDelay?: number }): {
    on(ev: string, cb: (line: string) => void): any;
    question(query: string, cb: (answer: string) => void): void;
    close(): void;
    [Symbol.asyncIterator](): AsyncIterableIterator<string>;
  };
}
declare module 'buffer' { export { Buffer }; }
declare module 'zlib' {
  export function gzipSync(buf: string | Uint8Array): Buffer;
  export function gunzipSync(buf: Uint8Array): Buffer;
}
declare module 'assert' {
  function assert(value: unknown, message?: string): asserts value;
  namespace assert {
    function strictEqual<T>(actual: unknown, expected: T, message?: string): asserts actual is T;
    function deepStrictEqual<T>(actual: unknown, expected: T, message?: string): asserts actual is T;
    function ok(value: unknown, message?: string): asserts value;
    function throws(fn: () => unknown, message?: string): void;
  }
  export default assert;
}
`;

  const reactAmbientDts = `
declare module 'react' {
  export type ReactNode = string | number | boolean | null | undefined | JSX.Element | ReactNode[];
  export type ReactElement<P = Record<string, unknown>> = { type: unknown; props: P; key: string | number | null };
  export type FC<P = Record<string, never>> = (props: P & { children?: ReactNode }) => ReactElement | null;
  export type CSSProperties = Record<string, string | number | undefined>;
  export interface RefObject<T> { readonly current: T | null; }
  export interface MutableRefObject<T> { current: T; }
  export interface SyntheticEvent<T = Element> { currentTarget: T; target: EventTarget & T; preventDefault(): void; stopPropagation(): void; }
  export interface ChangeEvent<T = HTMLInputElement> extends SyntheticEvent<T> { target: EventTarget & T; }
  export interface FormEvent<T = HTMLFormElement> extends SyntheticEvent<T> {}
  export interface MouseEvent<T = Element> extends SyntheticEvent<T> { clientX: number; clientY: number; button: number; }
  export interface KeyboardEvent<T = Element> extends SyntheticEvent<T> { key: string; code: string; ctrlKey: boolean; shiftKey: boolean; altKey: boolean; metaKey: boolean; }
  export interface Context<T> { Provider: FC<{ value: T; children?: ReactNode }>; _currentValue?: T; }
  export type Dispatch<A> = (value: A) => void;
  export type SetStateAction<S> = S | ((prevState: S) => S);
  export function useState<T>(initialState: T | (() => T)): [T, Dispatch<SetStateAction<T>>];
  export function useState<T = undefined>(): [T | undefined, Dispatch<SetStateAction<T | undefined>>];
  export function useEffect(effect: () => void | (() => void), deps?: readonly unknown[]): void;
  export function useLayoutEffect(effect: () => void | (() => void), deps?: readonly unknown[]): void;
  export function useMemo<T>(factory: () => T, deps: readonly unknown[]): T;
  export function useCallback<T extends (...args: never[]) => unknown>(callback: T, deps: readonly unknown[]): T;
  export function useRef<T>(initialValue: T): MutableRefObject<T>;
  export function useRef<T>(initialValue: T | null): RefObject<T>;
  export function useContext<T>(context: Context<T>): T;
  export function useReducer<S, A>(reducer: (state: S, action: A) => S, initialState: S): [S, Dispatch<A>];
  export function useId(): string;
  export function useTransition(): [boolean, (callback: () => void) => void];
  export function useDeferredValue<T>(value: T): T;
  export function useSyncExternalStore<T>(subscribe: (onStoreChange: () => void) => () => void, getSnapshot: () => T, getServerSnapshot?: () => T): T;
  export function useImperativeHandle<T, R extends T>(ref: RefObject<T> | ((v: T | null) => void) | null | undefined, init: () => R, deps?: readonly unknown[]): void;
  export function createContext<T>(defaultValue: T): Context<T>;
  export function memo<P>(component: FC<P>): FC<P>;
  export function forwardRef<T, P = Record<string, never>>(render: (props: P, ref: RefObject<T>) => ReactElement | null): FC<P & { ref?: RefObject<T> }>;
  export function Fragment(props: { children?: ReactNode }): ReactElement | null;
  export const StrictMode: FC<{ children?: ReactNode }>;
  const React: {
    useState: typeof useState;
    useEffect: typeof useEffect;
    useLayoutEffect: typeof useLayoutEffect;
    useMemo: typeof useMemo;
    useCallback: typeof useCallback;
    useRef: typeof useRef;
    useContext: typeof useContext;
    useReducer: typeof useReducer;
    useId: typeof useId;
    useTransition: typeof useTransition;
    useDeferredValue: typeof useDeferredValue;
    useSyncExternalStore: typeof useSyncExternalStore;
    useImperativeHandle: typeof useImperativeHandle;
    createContext: typeof createContext;
    memo: typeof memo;
    forwardRef: typeof forwardRef;
    Fragment: typeof Fragment;
    StrictMode: typeof StrictMode;
  };
  export default React;
}

declare module 'react/jsx-runtime' {
  import type { ReactNode, ReactElement } from 'react';
  export function jsx(type: unknown, props: Record<string, unknown>, key?: string | number): ReactElement;
  export function jsxs(type: unknown, props: Record<string, unknown>, key?: string | number): ReactElement;
  export function Fragment(props: { children?: ReactNode }): ReactElement | null;
}

declare module 'react-dom/client' {
  import type { ReactNode } from 'react';
  export interface Root { render(children: ReactNode): void; unmount(): void; }
  export function createRoot(container: Element | DocumentFragment): Root;
  export function hydrateRoot(container: Element | Document, initialChildren: ReactNode): Root;
}

declare namespace JSX {
  interface Element { type?: unknown; props?: Record<string, unknown>; key?: string | number | null; }
  interface ElementChildrenAttribute { children: Record<string, unknown>; }
  interface CommonAttrs {
    className?: string;
    htmlFor?: string;
    id?: string;
    key?: string | number | null;
    ref?: { current: unknown } | ((instance: unknown) => void) | null;
    style?: Record<string, string | number | undefined>;
    title?: string;
    role?: string;
    tabIndex?: number;
    hidden?: boolean;
    disabled?: boolean;
    checked?: boolean;
    defaultChecked?: boolean;
    value?: string | number | readonly string[];
    defaultValue?: string | number | readonly string[];
    placeholder?: string;
    type?: string;
    name?: string;
    href?: string;
    src?: string;
    alt?: string;
    target?: string;
    rel?: string;
    width?: string | number;
    height?: string | number;
    rows?: number;
    cols?: number;
    colSpan?: number;
    rowSpan?: number;
    min?: string | number;
    max?: string | number;
    step?: string | number;
    required?: boolean;
    readOnly?: boolean;
    autoFocus?: boolean;
    multiple?: boolean;
    open?: boolean;
    d?: string;
    cx?: string | number;
    cy?: string | number;
    r?: string | number;
    x?: string | number;
    y?: string | number;
    viewBox?: string;
    fill?: string;
    stroke?: string;
    strokeWidth?: string | number;
    children?: unknown;
    onClick?: (e: unknown) => void;
    onChange?: (e: unknown) => void;
    onInput?: (e: unknown) => void;
    onSubmit?: (e: unknown) => void;
    onKeyDown?: (e: unknown) => void;
    onKeyUp?: (e: unknown) => void;
    onFocus?: (e: unknown) => void;
    onBlur?: (e: unknown) => void;
    [dataOrAria: \`data-\${string}\`]: string | number | boolean | undefined;
    [ariaAttr: \`aria-\${string}\`]: string | number | boolean | undefined;
  }
  interface IntrinsicElements {
    div: CommonAttrs; span: CommonAttrs; p: CommonAttrs;
    h1: CommonAttrs; h2: CommonAttrs; h3: CommonAttrs; h4: CommonAttrs; h5: CommonAttrs; h6: CommonAttrs;
    section: CommonAttrs; article: CommonAttrs; aside: CommonAttrs; header: CommonAttrs; footer: CommonAttrs; main: CommonAttrs; nav: CommonAttrs;
    dialog: CommonAttrs; details: CommonAttrs; summary: CommonAttrs; canvas: CommonAttrs;
    svg: CommonAttrs; path: CommonAttrs; circle: CommonAttrs; rect: CommonAttrs; line: CommonAttrs;
    video: CommonAttrs; audio: CommonAttrs; source: CommonAttrs;
    button: CommonAttrs; form: CommonAttrs; input: CommonAttrs; select: CommonAttrs; option: CommonAttrs; optgroup: CommonAttrs; textarea: CommonAttrs; label: CommonAttrs; fieldset: CommonAttrs; legend: CommonAttrs;
    ul: CommonAttrs; ol: CommonAttrs; li: CommonAttrs; dl: CommonAttrs; dt: CommonAttrs; dd: CommonAttrs;
    table: CommonAttrs; thead: CommonAttrs; tbody: CommonAttrs; tfoot: CommonAttrs; tr: CommonAttrs; th: CommonAttrs; td: CommonAttrs;
    a: CommonAttrs; img: CommonAttrs; picture: CommonAttrs; iframe: CommonAttrs;
    figure: CommonAttrs; figcaption: CommonAttrs; progress: CommonAttrs; meter: CommonAttrs;
    blockquote: CommonAttrs; code: CommonAttrs; pre: CommonAttrs; hr: CommonAttrs; br: CommonAttrs;
    strong: CommonAttrs; em: CommonAttrs; small: CommonAttrs; mark: CommonAttrs; time: CommonAttrs;
  }
}
`;

  if (monaco.typescript.typescriptDefaults) {
    monaco.typescript.typescriptDefaults.setCompilerOptions(compilerOptions);
    monaco.typescript.typescriptDefaults.setEagerModelSync(true);
    monaco.typescript.typescriptDefaults.addExtraLib(nodeAmbientDts, 'file:///node_modules/@types/node/index.d.ts');
    monaco.typescript.typescriptDefaults.addExtraLib(reactAmbientDts, 'file:///node_modules/@types/react/index.d.ts');
  }
  if (monaco.typescript.javascriptDefaults) {
    monaco.typescript.javascriptDefaults.setCompilerOptions(compilerOptions);
    monaco.typescript.javascriptDefaults.setEagerModelSync(true);
    monaco.typescript.javascriptDefaults.addExtraLib(nodeAmbientDts, 'file:///node_modules/@types/node/index.d.ts');
    monaco.typescript.javascriptDefaults.addExtraLib(reactAmbientDts, 'file:///node_modules/@types/react/index.d.ts');
  }
}

try {
  if (typeof window !== 'undefined') {
    try {
      localStorage.removeItem('uai_student_token');
      localStorage.removeItem('uai_portal_token');
      localStorage.removeItem('uai_faculty_token');
    } catch { /* ignore */ }
    if (window.sessionStorage) {
      sessionStorage.removeItem('uai_chunk_reloaded');
      sessionStorage.removeItem('uai_chunk_err_reloaded');

      // Require fresh login whenever app/browser window is closed and reopened (including
      // Chrome "Continue where you left off" / tab restoration), while keeping quick F5 reloads
      // and bootstrap_token exam handoffs seamless.
      const params = new URLSearchParams(window.location.search || '');
      const hasBootstrap = Boolean((params.get('bootstrap_token') || '').trim());
      if (!hasBootstrap) {
        const navEntries = window.performance?.getEntriesByType?.('navigation');
        const navType = (navEntries && navEntries[0]?.type) || '';
        const unloadTs = Number(sessionStorage.getItem('uai_tab_unload_ts') || 0);
        const aliveTs = Number(sessionStorage.getItem('uai_tab_alive_ts') || 0);
        const lastTs = unloadTs || aliveTs;
        const isQuickReload = navType === 'reload' && lastTs > 0 && (Date.now() - lastTs) <= 3500;
        if (!isQuickReload) {
          sessionStorage.removeItem('uai_student_token');
          sessionStorage.removeItem('uai_portal_token');
          sessionStorage.removeItem('uai_faculty_token');
          sessionStorage.removeItem('uai_kiosk');
        }
      }
      sessionStorage.removeItem('uai_tab_unload_ts');
      const pulseAlive = () => {
        try { sessionStorage.setItem('uai_tab_alive_ts', String(Date.now())); } catch { /* ignore */ }
      };
      pulseAlive();
      window.setInterval(pulseAlive, 1000);
      window.addEventListener('pagehide', () => {
        try { sessionStorage.setItem('uai_tab_unload_ts', String(Date.now())); } catch { /* ignore */ }
      });
    }
  }
} catch {
  /* ignore */
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <BrandingProvider>
        <App />
      </BrandingProvider>
    </ErrorBoundary>
  </StrictMode>,
);
