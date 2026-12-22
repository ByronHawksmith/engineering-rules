/** Bounded lexer that ignores strings/comments and reports identifiers. */

const IDENTIFIER = /[A-Za-z_$]/;
const IDENTIFIER_PART = /[A-Za-z0-9_$]/;

export interface LexerToken {
  value: string;
  line: number;
}

class Lexer {
  source: string;
  index: number;
  line: number;
  tokens: LexerToken[];

  constructor(source: string) {
    this.source = source;
    this.index = 0;
    this.line = 1;
    this.tokens = [];
  }

  skipString(quote: string): void {
    this.index += 1;
    while (this.index < this.source.length) {
      const character = this.source[this.index];
      if (character === '\\') {
        this.index += 2;
        continue;
      }
      if (character === '\n') this.line += 1;
      this.index += 1;
      if (character === quote) return;
    }
  }

  template(): void {
    this.index += 1;
    while (this.index < this.source.length) {
      const character = this.source[this.index];
      if (character === '`') {
        this.index += 1;
        return;
      }
      if (character === '\\') {
        if (this.source[this.index + 1] === '\n') this.line += 1;
        this.index += 2;
        continue;
      }
      if (character === '$' && this.source[this.index + 1] === '{') {
        this.index += 2;
        this.scan(true);
        continue;
      }
      if (character === '\n') this.line += 1;
      this.index += 1;
    }
  }

  skipBlockComment(): void {
    this.index += 2;
    while (
      this.index < this.source.length &&
      !(this.source[this.index] === '*' && this.source[this.index + 1] === '/')
    ) {
      if (this.source[this.index] === '\n') this.line += 1;
      this.index += 1;
    }
    this.index += 2;
  }

  consumeComment(): boolean {
    if (this.source[this.index] !== '/') return false;
    const next = this.source[this.index + 1];
    if (next === '/') {
      while (this.index < this.source.length && this.source[this.index] !== '\n') {
        this.index += 1;
      }
      return true;
    }
    if (next === '*') {
      this.skipBlockComment();
      return true;
    }
    return false;
  }

  consumeQuoted(): boolean {
    const character = this.source[this.index];
    if (character === "'" || character === '"') {
      this.skipString(character);
      return true;
    }
    if (character === '`') {
      this.template();
      return true;
    }
    return false;
  }

  consumeIdentifier(): boolean {
    const character = this.source[this.index];
    if (!IDENTIFIER.test(character)) return false;
    const start = this.index;
    const tokenLine = this.line;
    this.index += 1;
    while (this.index < this.source.length && IDENTIFIER_PART.test(this.source[this.index])) {
      this.index += 1;
    }
    this.tokens.push({ value: this.source.slice(start, this.index), line: tokenLine });
    return true;
  }

  brace(character: string, depth: number, stopAtBrace: boolean): number {
    if (character === '{') {
      this.index += 1;
      return depth + 1;
    }
    if (character !== '}') {
      this.index += 1;
      return depth;
    }
    if (stopAtBrace && depth === 0) {
      this.index += 1;
      return -1;
    }
    this.index += 1;
    return depth > 0 ? depth - 1 : depth;
  }

  scan(stopAtBrace: boolean): void {
    let braceDepth = 0;
    while (this.index < this.source.length) {
      const character = this.source[this.index];
      if (character === '\n') {
        this.line += 1;
        this.index += 1;
      } else if (/[ \t\r]/.test(character)) {
        this.index += 1;
      } else if (this.consumeComment() || this.consumeQuoted() || this.consumeIdentifier()) {
        continue;
      } else {
        braceDepth = this.brace(character, braceDepth, stopAtBrace);
        if (braceDepth < 0) return;
      }
    }
  }
}

export function lex(source: string): LexerToken[] {
  const lexer = new Lexer(source);
  lexer.scan(false);
  return lexer.tokens;
}
