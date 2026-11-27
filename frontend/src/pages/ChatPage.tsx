import ChatView from "../components/ChatView";
import { TopBar } from "../components/TopBar";

export default function ChatPage() {
  return (
    <div className="flex h-full flex-col">
      <TopBar />
      <ChatView variant="full" />
    </div>
  );
}
