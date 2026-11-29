import { readFileSync } from 'node:fs';
import postcss from 'postcss';
import { parseSync } from 'rolldown/utils';

function positionAt(source, offset) {
  const lines = source.slice(0, offset).split(/\r\n|[\r\n\u2028\u2029]/);
  return `${lines.length}:${lines.at(-1).length + 1}`;
}

function syntaxIssue(name, source) {
  if (name.endsWith('.css')) {
    try {
      postcss.parse(source, { map: false });
    } catch (error) {
      if (error.name !== 'CssSyntaxError') throw error;
      return `${name}:${error.line}:${error.column}: ${error.reason}`;
    }
  } else if (name.endsWith('.json')) {
    try {
      JSON.parse(source);
    } catch (error) {
      const match = / at position (\d+)/.exec(error.message);
      const offset = match ? Number(match[1]) : error.message.includes('end of JSON input') ? source.length : null;
      const location = offset === null ? name : `${name}:${positionAt(source, offset)}`;
      return `${location}: ${error.message.split(/ at position |, "/)[0]}`;
    }
  } else {
    // Parsing text never resolves an import or loads a working project's configuration.
    const issue = parseSync(name, source).errors.find(error => error.severity === 'Error');
    if (issue) {
      const offset = issue.labels[0]?.start;
      const location = offset === undefined ? name : `${name}:${positionAt(source, offset)}`;
      return `${location}: ${issue.message}`;
    }
  }
}

const issues = [];
for (const [name, source] of Object.entries(JSON.parse(readFileSync(0, 'utf8')))) {
  const issue = syntaxIssue(name, source);
  if (issue) issues.push(issue.replace(/[\r\n]+/g, ' ').slice(0, 400));
  if (issues.length === 5) break;
}
process.stdout.write(JSON.stringify(issues));
