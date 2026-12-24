/*
 * Junta, recorta ou cruza dois caminhos de SVG (Paper.js) e escreve o "d" do resultado.
 *   node design/svg/formas.mjs unir|subtrair|cruzar "<d da 1ª>" "<d da 2ª>"
 * "subtrair" tira a 2ª da 1ª. O traço não conta: só a forma preenchida.
 */
import paper from 'paper-jsdom';

const OPERACOES = { unir: 'unite', subtrair: 'subtract', cruzar: 'intersect' };
const [operacao, a, b] = process.argv.slice(2);
if (!OPERACOES[operacao] || !a || !b) {
  console.error('Uso: node design/svg/formas.mjs unir|subtrair|cruzar "<d da 1ª>" "<d da 2ª>"');
  process.exit(1);
}
paper.setup(new paper.Size(100, 100));
const resultado = new paper.CompoundPath(a)[OPERACOES[operacao]](new paper.CompoundPath(b));
if (resultado.isEmpty()) {
  console.error('As formas não se encontram: o resultado é vazio.');
  process.exit(1);
}
console.log(resultado.exportSVG({ precision: 2 }).getAttribute('d'));
