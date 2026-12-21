import { Deploy } from "@/components/Deploy"
import { Features } from "@/components/Features"
import { GetStarted } from "@/components/GetStarted"
import { Hero } from "@/components/Hero"
import { HowItWorks } from "@/components/HowItWorks"
import { Principles } from "@/components/Principles"
import { Roadmap } from "@/components/Roadmap"
import { Screenshots } from "@/components/Screenshots"
import { SiteFooter } from "@/components/SiteFooter"
import { SiteHeader } from "@/components/SiteHeader"
import { SkipLink } from "@/components/SkipLink"

export default function App() {
  return (
    <>
      <SkipLink />
      <SiteHeader />
      <main id="main" tabIndex={-1} className="outline-none">
        <Hero />
        <HowItWorks />
        <Features />
        <Screenshots />
        <Deploy />
        <Principles />
        <Roadmap />
        <GetStarted />
      </main>
      <SiteFooter />
    </>
  )
}
