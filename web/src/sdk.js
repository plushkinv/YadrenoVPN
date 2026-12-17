/** Version 1 UI contract. Business permissions and effects remain HTTP-owned. */
export { useApp, useAction, useResource, useBack } from './runtime/context.js';
export { Button, PageHeading, Badge, RowButton, Dialog, CheckList } from './components/Ui.js';
export { Field, Failure, Resource, Form } from './components/Forms.js';
export { NativeConnection } from './components/NativeConnection.js';
export { money, date, subscriptionView } from './runtime/format.js';
export const uiContractVersion = 1;
export { moduleApi, mutationKey, ApiError } from '../sdk/api/client.js';

export { el, localState, elementRef, afterUpdate, memoize } from '../sdk/dom.js';
export { template } from './runtime/templates.js';
