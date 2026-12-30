import { Signup } from "@/components/signup";
import { chatUrl } from "@/lib/whatsapp";
import styles from "./landing.module.css";

export default function Home() {
  return (
    <main className={styles.landing}>
      <img className={styles.logo} src="/logo.svg" alt="nino" width={362} height={131} />
      <div className={styles.center}>
        <Signup chat={chatUrl("Oi, nino!")} />
      </div>
    </main>
  );
}
