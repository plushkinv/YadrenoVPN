export function readConfiguration() {
  const element = document.getElementById('ui-application');
  if (!element?.textContent) throw new Error('Application descriptor is missing');
  return JSON.parse(element.textContent);
}
export const customization = readConfiguration();
