import '../styles/globals.css'
import Head from 'next/head' // Importar Head
// import Header from '../components/Header'
// import Footer from '../components/Footer'

function MyApp({ Component, pageProps }) {
  return (
    <>
      <Head>
        <title>Cuestión de Datos</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta name="description" content="Análisis de datos y políticas públicas en Colombia" />
        <link key="icon-ico" rel="icon" href="/images/favicon_io/favicon.ico" sizes="32x32" />
        <link key="icon-svg" rel="icon" href="/images/favicon_io/icon.svg" type="image/svg+xml" />
        <link key="icon-apple" rel="apple-touch-icon" href="/images/favicon_io/apple-touch-icon.png" />
      </Head>
      {/* <Header /> */}
      <Component {...pageProps} />
      {/* <Footer /> */}
    </>
  )
}

export default MyApp
