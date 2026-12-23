import nextCoreWebVitals from 'eslint-config-next/core-web-vitals'

const eslintConfig = [
  { ignores: ['.next/**', 'node_modules/**', 'test-results/**', 'next-env.d.ts'] },
  ...nextCoreWebVitals,
  {
    rules: {
      'react/no-danger': 'error',
      // Reglas que llegan con eslint-plugin-react-hooks 7 (Next 16). Señalan
      // código previo a la actualización: quedan visibles como aviso, sin
      // bloquear, hasta que se refactorice en un cambio propio.
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/refs': 'warn',
    },
  },
]

export default eslintConfig
