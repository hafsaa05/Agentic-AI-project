import MarketingShell from '../components/layout/MarketingShell';
import MarketingNavbar from '../components/layout/MarketingNavbar';
import MarketingFooter from '../components/layout/MarketingFooter';
import HeroSection from '../components/landing/HeroSection';
import ExperienceSection from '../components/landing/ExperienceSection';
import ProblemSection from '../components/landing/ProblemSection';
import SubjectsSection from '../components/landing/SubjectsSection';
import ComparisonSection from '../components/landing/ComparisonSection';
import SampleLessonsSection from '../components/landing/SampleLessonsSection';
import FounderStorySection from '../components/landing/FounderStorySection';
import FaqSection from '../components/landing/FaqSection';
import FinalCtaSection from '../components/landing/FinalCtaSection';

export default function LandingPage() {
  return (
    <MarketingShell>
      <MarketingNavbar showAnchors />
      <HeroSection />
      <ExperienceSection />
      <ProblemSection />
      <SubjectsSection />
      <ComparisonSection />
      <SampleLessonsSection />
      <FounderStorySection />
      <FinalCtaSection />
      <FaqSection />
      <MarketingFooter />
    </MarketingShell>
  );
}
