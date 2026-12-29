import SiteNav from "../components/SiteNav";

export default function BlogsPage() {
  return (
    <main className="page-transition">
      <SiteNav current="Blogs" />
      <section className="content-page">
        <div className="eyebrow"><span className="eyebrow-dot" /> From the studio</div>
        <h1>Blogs</h1>
        <p>Ideas, workflows, and stories from the creator community.</p>
      </section>
    </main>
  );
}
