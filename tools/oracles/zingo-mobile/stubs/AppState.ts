// Stand-in for zingo-mobile's `@app/AppState` barrel, which pulls in React Native.
// The three names parseZcashURI uses are re-exported from Zingo's own files, unchanged.
export { GlobalConst } from '@zingo/app/AppState/const/GlobalConst';
export { ZcashUriFieldEnum } from '@zingo/app/AppState/enums/ZcashUriFieldEnum';
export { errorKeyed } from '@zingo/app/AppState/types/Result';
export type ServerType = { chainName: string };
export type ErrorKeyed<K extends string> = { kind: 'error'; errorKey: K; param?: string };
