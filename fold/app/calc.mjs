// Small, explicit arithmetic grammar. Nothing in a note is executable code.
const functions = new Map([
  ['max', Math.max],
  ['min', Math.min],
  ['abs', Math.abs],
  ['sqrt', Math.sqrt],
])
const reserved = new Set([
  ...Object.getOwnPropertyNames(Object.prototype),
  'prototype',
  'Infinity',
  'NaN',
  ...functions.keys(),
])
const namePattern = /^\p{L}[\p{L}0-9_]*$/u
const maxLength = 16_384

function fail(message) {
  throw new Error(message)
}

function finite(value) {
  if (!Number.isFinite(value)) fail('计算结果超出范围或不是实数')
  return value === 0 ? 0 : value
}

function tokenize(expr) {
  // Only normalize arithmetic symbols, never variable names or the stored source.
  const text = expr
    .replace(/[（）＋－＊／＾，]/gu, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0))
    .replaceAll('×', '*')
    .replaceAll('÷', '/')
    .replaceAll('−', '-')
  const tokens = text.match(/(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|\p{L}[\p{L}0-9_]*|\S/gu) || []
  if (tokens.length > 512) fail('算式太长，请拆成几行')
  return tokens
}

const isNumber = (token) => /^(?:\d|\.\d)/.test(token)
const literal = (tokens) =>
  (tokens.length === 1 && isNumber(tokens[0])) ||
  (tokens.length === 2 && ['+', '-'].includes(tokens[0]) && isNumber(tokens[1]))

function calculate(tokens, values) {
  let index = 0
  function take(symbol) {
    if (tokens[index] !== symbol) return false
    index++
    return true
  }
  function close() {
    if (!take(')')) fail('请检查右括号或参数之间的逗号')
  }
  function atom(depth) {
    if (take('(')) {
      const value = sum(depth + 1)
      close()
      return value
    }
    const token = tokens[index++]
    if (isNumber(token)) return finite(Number(token))
    if (!token || !namePattern.test(token)) fail('这里需要数字、变量或括号内的算式')
    if (take('(')) {
      const fn = functions.get(token)
      if (!fn) fail('仅支持 max、min、abs 和 sqrt 函数')
      if (take(')')) fail(token + ' 至少需要一个参数')
      const args = [sum(depth + 1)]
      while (take(',')) args.push(sum(depth + 1))
      close()
      if ((token === 'abs' || token === 'sqrt') && args.length !== 1) fail(token + ' 只接受一个参数')
      if (token === 'sqrt' && args[0] < 0) fail('负数不能开平方')
      return finite(fn(...args))
    }
    if (!values.has(token)) fail('请先在前面的行中定义「' + token + '」')
    return values.get(token)
  }
  // Right-associative powers, with -2^2 = -(2^2) and 2^-2 = 0.25.
  function unary(depth) {
    if (depth > 32) fail('算式嵌套太深，请拆成几行')
    if (take('+')) return unary(depth + 1)
    if (take('-')) return -unary(depth + 1)
    const base = atom(depth)
    return take('^') ? finite(base ** unary(depth + 1)) : base
  }
  function product(depth) {
    let value = unary(depth)
    while (tokens[index] === '*' || tokens[index] === '/') {
      const op = tokens[index++]
      const right = unary(depth)
      if (op === '/' && right === 0) fail('除数不能为零')
      value = finite(op === '*' ? value * right : value / right)
    }
    return value
  }
  function sum(depth) {
    let value = product(depth)
    while (tokens[index] === '+' || tokens[index] === '-') {
      const op = tokens[index++]
      const right = product(depth)
      value = finite(op === '+' ? value + right : value - right)
    }
    return value
  }

  const value = sum(0)
  if (index !== tokens.length) fail('多余的符号或缺少运算符，请检查「' + tokens[index] + '」')
  return finite(value)
}

// A parameter is exactly one numeric literal, optionally signed.
// Keep comments, whitespace and line endings intact when replacing its value.
export function sheet(source, overrides = {}) {
  if (typeof source !== 'string' || !source.trim()) fail('请先写一行算式，例如 等待 = 0')
  if (source.length > maxLength) fail('算式文本不能超过 16384 个字符')
  if (!overrides || typeof overrides !== 'object' || Array.isArray(overrides)) fail('请按变量名提供参数')
  const changes = new Map()
  for (const name of Object.keys(overrides)) {
    const value = Object.getOwnPropertyDescriptor(overrides, name)?.value
    if (!Number.isFinite(value)) fail('参数「' + name + '」需要是有限数值')
    changes.set(name, finite(value))
  }
  const inputs = [],
    outputs = [],
    values = new Map()
  const parts = source.split(/(\r\n|\r|\n)/)
  if (parts.length > 2 * 160) fail('算式文本不能超过 160 行')
  for (let i = 0; i < parts.length; i += 2) {
    const code = parts[i].split('#', 1)[0]
    if (!code.trim()) continue
    try {
      const eq = code.search(/[=＝]/)
      if (eq < 0) fail('请按「变量名 = 算式」书写')
      const name = code.slice(0, eq).trim()
      if (!namePattern.test(name) || name.length > 64 || reserved.has(name))
        fail('请使用以汉字或字母开头的有效变量名，避开保留字')
      if (values.has(name)) fail('变量「' + name + '」已定义，请换一个名称')
      const rhs = code.slice(eq + 1)
      let expr = rhs.trim()
      const tokens = tokenize(expr)
      let value = calculate(tokens, values)
      const input = literal(tokens)
      if (changes.has(name)) {
        if (!input) fail('只能改动单个数字定义的参数')
        const next = changes.get(name)
        if (next !== value) {
          const start = eq + 1 + rhs.length - rhs.trimStart().length
          parts[i] = parts[i].slice(0, start) + next + parts[i].slice(start + expr.length)
          expr = String(next)
          value = next
        }
        changes.delete(name)
      }
      values.set(name, value)
      const rows = input ? inputs : outputs
      rows.push({ name, value, expr })
    } catch (error) {
      fail('第 ' + (i / 2 + 1) + ' 行：' + error.message)
    }
  }
  if (!values.size) fail('请先写一行算式，例如 等待 = 0')
  if (changes.size) fail('未找到参数「' + changes.keys().next().value + '」')
  const result = parts.join('')
  if (result.length > maxLength) fail('修改后的算式文本过长，请拆分')
  return { inputs, outputs, source: result }
}

// Ignore examples inside other fenced blocks, and never run an unfinished block.
export function extractSheet(text) {
  if (typeof text !== 'string') return ''
  const lines = text.split(/\r\n|\r|\n/)
  let fence
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (!fence) {
      const match = /^( {0,3})(\x60{3,}|~{3,})(.*)$/.exec(line)
      if (!match || (match[2][0] === '\x60' && match[3].includes('\x60'))) continue
      fence = {
        marker: match[2],
        indent: match[1].length,
        start: i + 1,
        calc: /^calc(?:\s|$)/i.test(match[3].trim()),
      }
    } else {
      const close = /^ {0,3}(\x60{3,}|~{3,})[ \t]*$/.exec(line)
      if (!close || !close[1].startsWith(fence.marker)) continue
      if (fence.calc) {
        return lines
          .slice(fence.start, i)
          .map((row) => row.slice(Math.min(fence.indent, row.match(/^ */)[0].length)))
          .join('\n')
      }
      fence = undefined
    }
  }
  return ''
}
