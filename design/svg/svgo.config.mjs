// Limpa um SVG sem mudar o que o site usa dele: classes, viewBox, currentColor e aria-*.
export default {
  multipass: true,
  js2svg: { indent: 0, pretty: false },
  plugins: [
    {
      name: 'preset-default',
      params: {
        overrides: {
          convertPathData: { floatPrecision: 2 },
          convertTransform: { floatPrecision: 3 },
          cleanupIds: false, // o recorte #face-da-peca mora em outro arquivo
          mergePaths: false, // cada parte continua separada, para o CSS alcançar
          removeUnknownsAndDefaults: false, // tiraria o focusable="false" dos ícones
        },
      },
    },
  ],
};
