
import { useCallback, useEffect, useState, useRef } from "react";
import ReactMarkdown from "react-markdown";
import {
  ShoppingBag,
  MessageCircle,
  Plus,
  Send,
  Utensils,
  MapPin,
  Leaf,
  ShieldCheck,
  RefreshCw,
  LogOut,
  ChevronDown,
  Bot,
  User,
  Sparkles,
  X,
  Save,
  Pencil,
} from "lucide-react";
import "./App.css";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

function money(value) {
  return `₹${Number(value || 0).toLocaleString("en-IN")}`;
}

function App() {
  const [token, setToken] = useState(
    () => localStorage.getItem("twiggy_token") || ""
  );

  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState("veg");
  const [budget, setBudget] = useState(500);
  const [allergens, setAllergens] = useState("");
  const [address, setAddress] = useState("");

  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);

  const [messages, setMessages] = useState([]);
  const [message, setMessage] = useState("");

  const [loading, setLoading] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [error, setError] = useState("");

  const [mobileCartOpen, setMobileCartOpen] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [profileEditMode, setProfileEditMode] = useState(false);

  const messagesEndRef = useRef(null);

  const api = useCallback(
    async (path, options = {}, activeToken = token) => {
      const response = await fetch(`${API}${path}`, {
        ...options,
        headers: {
          "Content-Type": "application/json",
          ...(activeToken
            ? { Authorization: `Bearer ${activeToken}` }
            : {}),
          ...options.headers,
        },
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          data.detail || `Request failed (${response.status})`
        );
      }

      return data;
    },
    [token]
  );

  const loadSession = useCallback(
    async (activeToken = token) => {
      const [profileData, cartData] = await Promise.all([
        api("/api/me", {}, activeToken),
        api("/api/cart", {}, activeToken),
      ]);

      setProfile(profileData);
      setCart(cartData);

      setCity(profileData.city || "Bengaluru");
      setDiet(profileData.diet || "veg");
      setBudget(profileData.budget ?? 500);

      const allergyValue = profileData.allergens;

      setAllergens(
        Array.isArray(allergyValue)
          ? allergyValue.join(", ")
          : allergyValue || ""
      );

      setAddress(profileData.address || "");
    },
    [api, token]
  );

  // Load the existing session when a saved token is available.
  useEffect(() => {
    if (!token) return;

    let cancelled = false;

    Promise.resolve()
      .then(() => {
        if (cancelled) return;
        return loadSession(token);
      })
      .catch((err) => {
        if (cancelled) return;

        setError(err.message);

        if (err.message.toLowerCase().includes("token")) {
          localStorage.removeItem("twiggy_token");
          setToken("");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token, loadSession]);

  // Keep the latest chat message visible.
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: "smooth",
    });
  }, [messages, loading]);

  async function createSession(event) {
    event.preventDefault();
    setError("");
    setLoading(true);

    try {
      const data = await api(
        "/api/eval/token",
        {
          method: "POST",
          body: JSON.stringify({
            city: city.trim(),
            diet,
            budget: Number(budget),
            allergens: allergens
              .split(",")
              .map((item) => item.trim().toLowerCase())
              .filter(Boolean),
            address: address.trim() || null,
          }),
        },
        ""
      );

      localStorage.setItem("twiggy_token", data.token);
      setToken(data.token);

      await loadSession(data.token);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function sendMessage(event) {
    event.preventDefault();

    const text = message.trim();

    if (!text || loading) return;

    setMessages((previous) => [
      ...previous,
      {
        role: "user",
        text,
        id: Date.now(),
      },
    ]);

    setMessage("");
    setLoading(true);
    setError("");

    try {
      const data = await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });

      const reply =
        data.reply ??
        data.response ??
        data.text ??
        "No response received.";

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          text:
            typeof reply === "string"
              ? reply
              : JSON.stringify(reply, null, 2),
          trace: data.tool_trace ?? data.tool_calls ?? [],
          id: Date.now() + 1,
        },
      ]);

      await loadSession();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function refreshCart() {
    try {
      const data = await api("/api/cart");
      setCart(data);
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }

  async function logout() {
    try {
      await api("/api/chat/session", {
        method: "DELETE",
      });
    } catch {
      // Clear the local session even if server cleanup fails.
    }

    localStorage.removeItem("twiggy_token");

    setToken("");
    setProfile(null);
    setCart(null);
    setMessages([]);
    setShowProfile(false);
    setProfileEditMode(false);
    setError("");
  }

  function startNewChat() {
    setMessages([]);
    setMessage("");
    setError("");
    setMobileCartOpen(false);
  }

  function openProfile() {
    setProfileEditMode(false);
    setShowProfile(true);
    setError("");
  }

  function cancelProfileEdit() {
    if (profile) {
      setCity(profile.city || "Bengaluru");
      setDiet(profile.diet || "veg");
      setBudget(profile.budget ?? 500);

      const allergyValue = profile.allergens;

      setAllergens(
        Array.isArray(allergyValue)
          ? allergyValue.join(", ")
          : allergyValue || ""
      );

      setAddress(profile.address || "");
    }

    setError("");
    setProfileEditMode(false);
  }

  async function saveProfile(event) {
    event.preventDefault();

    if (savingProfile) return;

    const numericBudget = Number(budget);
    const normalizedCity = city.trim();

    if (!normalizedCity) {
      setError("Please enter your city.");
      return;
    }

    if (!Number.isFinite(numericBudget) || numericBudget <= 0) {
      setError("Please enter a valid budget greater than zero.");
      return;
    }

    const payload = {
      city: normalizedCity,
      diet,
      budget: numericBudget,
      allergens: [
        ...new Set(
          allergens
            .split(",")
            .map((item) => item.trim().toLowerCase())
            .filter(Boolean)
        ),
      ],
      address: address.trim() || null,
    };

    setSavingProfile(true);
    setError("");

    try {
      const updatedProfile = await api("/api/me", {
        method: "PUT",
        body: JSON.stringify(payload),
      });

      // Update local state only after the backend confirms the save.
      setProfile(updatedProfile);
      setCity(updatedProfile.city);
      setDiet(updatedProfile.diet);
      setBudget(updatedProfile.budget);

      setAllergens(
        Array.isArray(updatedProfile.allergens)
          ? updatedProfile.allergens.join(", ")
          : ""
      );

      setAddress(updatedProfile.address || "");

      setProfileEditMode(false);
      setError("");
    } catch (err) {
      setError(`Could not save preferences: ${err.message}`);
    } finally {
      setSavingProfile(false);
    }
  }

  const cartItems = cart?.items || [];
  const cartTotal = cart?.total ?? 0;

  const itemCount = cartItems.reduce(
    (total, item) => total + Number(item.quantity || 0),
    0
  );

  if (!token) {
    return (
      <main className="setup-screen">
        <div className="setup-decoration decoration-one" />
        <div className="setup-decoration decoration-two" />

        <section className="setup-card">
          <div className="brand-mark">
            <Utensils size={25} />
          </div>

          <p className="eyebrow">
            YOUR PERSONAL FOOD ASSISTANT
          </p>

          <h1>
            Good food.<br />
            <span>Good decisions.</span>
          </h1>

          <p className="setup-description">
            Tell Genie what you love, what you avoid, and how much
            you want to spend. Let it find your next favourite meal.
          </p>

          <form onSubmit={createSession} className="setup-form">
            <label>
              <span>Your city</span>
              <div className="field-wrap">
                <MapPin size={17} />
                <input
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  required
                  placeholder="Enter your city"
                />
              </div>
            </label>

            <label>
              <span>Food preference</span>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value)}
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-vegetarian</option>
              </select>
            </label>

            <label>
              <span>Your budget</span>
              <div className="field-wrap">
                <span className="rupee-symbol">₹</span>
                <input
                  type="number"
                  min="1"
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                />
              </div>
            </label>

            <label>
              <span>Allergens to avoid</span>
              <input
                value={allergens}
                onChange={(e) => setAllergens(e.target.value)}
                placeholder="e.g. peanut, dairy"
              />
            </label>

            <label>
              <span>Delivery address (optional)</span>
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Enter your delivery address"
              />
            </label>

            <button
              className="primary-button setup-submit"
              disabled={loading}
            >
              {loading ? "Setting things up..." : "Start with Genie"}
              {!loading && <Sparkles size={17} />}
            </button>
          </form>

          <p className="setup-note">
            Demo session for assessment purposes. No password-based account.
          </p>

          {error && <p className="error-message">{error}</p>}
        </section>
      </main>
    );
  }

  return (
    <main className="app-layout">
      {/* LEFT SIDEBAR */}
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark small">
            <Utensils size={20} />
          </div>

          <div>
            <h2>
              twiggy<span>genie</span>
            </h2>
            <p>YOUR FOOD COMPANION</p>
          </div>
        </div>

        <button
          className="new-chat-button"
          onClick={startNewChat}
        >
          <Plus size={18} />
          <span>New conversation</span>
        </button>

        <div className="sidebar-section">
          <p className="sidebar-label">YOUR SPACE</p>

          <button
            type="button"
            className="sidebar-link active"
            onClick={startNewChat}
          >
            <MessageCircle size={17} />
            <span>Food assistant</span>
          </button>

          <button
            type="button"
            className="sidebar-link"
            onClick={() => setMobileCartOpen(true)}
          >
            <ShoppingBag size={17} />
            <span>Current order</span>

            {itemCount > 0 && (
              <span className="mini-count">{itemCount}</span>
            )}
          </button>
        </div>

        <div className="sidebar-profile">
          <button
            type="button"
            className="profile-summary profile-open-button"
            onClick={openProfile}
            title="View and edit profile"
          >
            <div className="avatar">
              <User size={18} />
            </div>

            <div>
              <strong>{profile?.city || city}</strong>
              <span>{profile?.diet || diet} preference</span>
            </div>
          </button>

          <button
            className="icon-button logout-button"
            onClick={logout}
            title="End session"
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      {/* MAIN CHAT */}
      <section className="main-area">
        <header className="main-header">
          <div>
            <p className="eyebrow">
              YOUR PERSONAL FOOD ASSISTANT
            </p>

            <h1>What are we craving today?</h1>

            <p className="header-subtitle">
              Discover restaurants, explore menus, and order through
              conversation.
            </p>
          </div>

          <button
            className="mobile-cart-button"
            onClick={() => setMobileCartOpen(true)}
          >
            <ShoppingBag size={18} />
            <span>{itemCount}</span>
          </button>
        </header>

        <div className="chat-content">
          <div className="chat-feed">
            {messages.length === 0 ? (
              <div className="welcome-content">
                <div className="genie-avatar">
                  <Bot size={30} />
                </div>

                <p className="welcome-kicker">HELLO, I'M GENIE</p>

                <h2>
                  Let's find something<br />
                  delicious.
                </h2>

                <p className="welcome-description">
                  Tell me what you're in the mood for. I'll take care
                  of finding options that match your preferences.
                </p>

                <div className="suggestion-grid">
                  {[
                    "Find vegetarian restaurants near me",
                    "Show me something under ₹300",
                    "I want a quick South Indian meal",
                    "Find highly rated restaurants in my city",
                  ].map((suggestion) => (
                    <button
                      key={suggestion}
                      className="suggestion-card"
                      onClick={() => setMessage(suggestion)}
                    >
                      <Sparkles size={15} />
                      <span>{suggestion}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="message-list">
                {messages.map((item) => (
                  <article
                    className={`chat-message ${item.role}`}
                    key={item.id}
                  >
                    <div className="message-avatar">
                      {item.role === "assistant" ? (
                        <Bot size={17} />
                      ) : (
                        <User size={17} />
                      )}
                    </div>

                    <div className="message-body">
                      <div className="message-author">
                        {item.role === "assistant" ? "Genie" : "You"}
                      </div>

                      <div className="markdown-content">
                        {item.role === "assistant" ? (
                          <ReactMarkdown>{item.text}</ReactMarkdown>
                        ) : (
                          <p>{item.text}</p>
                        )}
                      </div>

                      {item.trace?.length > 0 && (
                        <details className="tool-details">
                          <summary>
                            <ShieldCheck size={15} />
                            Tool activity · {item.trace.length}
                            <ChevronDown size={15} />
                          </summary>

                          <pre>
                            {JSON.stringify(item.trace, null, 2)}
                          </pre>
                        </details>
                      )}
                    </div>
                  </article>
                ))}

                {loading && (
                  <div className="thinking-indicator">
                    <div className="message-avatar">
                      <Bot size={17} />
                    </div>

                    <div>
                      <span>Genie is thinking</span>
                      <div className="typing-dots">
                        <i />
                        <i />
                        <i />
                      </div>
                    </div>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          <div className="composer-area">
            {error && <p className="error-message">{error}</p>}

            <form className="composer" onSubmit={sendMessage}>
              <input
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder="Ask Genie to find your next meal..."
                disabled={loading}
              />

              <button
                type="submit"
                className="send-button"
                disabled={loading || !message.trim()}
                aria-label="Send message"
              >
                <Send size={19} />
              </button>
            </form>

            <p className="composer-footnote">
              <ShieldCheck size={13} />
              Genie checks your dietary preferences before adding items
              to your cart.
            </p>
          </div>
        </div>
      </section>

      {/* RIGHT CART PANEL */}
      <aside
        className={`cart-sidebar ${
          mobileCartOpen ? "mobile-open" : ""
        }`}
      >
        <div className="cart-header">
          <div>
            <p className="eyebrow">YOUR SELECTION</p>
            <h2>
              Your cart <span>{itemCount}</span>
            </h2>
          </div>

          <div className="cart-header-actions">
            <button
              className="icon-button"
              onClick={refreshCart}
              title="Refresh cart"
            >
              <RefreshCw size={17} />
            </button>

            <button
              className="icon-button mobile-close"
              onClick={() => setMobileCartOpen(false)}
              title="Close cart"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {cartItems.length === 0 ? (
          <div className="empty-cart">
            <div className="empty-cart-icon">
              <ShoppingBag size={27} />
            </div>

            <h3>Your cart is waiting</h3>

            <p>
              When you find something delicious, ask Genie to add it here.
            </p>
          </div>
        ) : (
          <>
            {cart.restaurant && (
              <div className="cart-restaurant">
                <Utensils size={16} />
                <span>{cart.restaurant}</span>
              </div>
            )}

            <div className="cart-items">
              {cartItems.map((item, index) => (
                <div
                  className="cart-item"
                  key={`${item.dish_id}-${index}`}
                >
                  <div className="food-icon">
                    <Leaf size={17} />
                  </div>

                  <div className="cart-item-info">
                    <strong>{item.dish_name}</strong>
                    <span>
                      {item.dish_id} · Qty {item.quantity}
                    </span>
                  </div>

                  <strong className="item-price">
                    {money(
                      item.item_total ??
                      item.unit_price * item.quantity
                    )}
                  </strong>
                </div>
              ))}
            </div>

            <div className="cart-total">
              <div>
                <span>Subtotal</span>
                <strong>{money(cartTotal)}</strong>
              </div>

              <div>
                <span>Delivery fee</span>
                <span>As calculated at checkout</span>
              </div>

              <div className="total-line">
                <span>Total</span>
                <strong>{money(cartTotal)}</strong>
              </div>
            </div>

            <div className="cart-hint">
              <ShieldCheck size={16} />
              <span>
                Review your order with Genie before confirming.
              </span>
            </div>
          </>
        )}

        <div className="cart-footer">
          <div className="profile-chip">
            <div className="profile-chip-icon">
              <Leaf size={16} />
            </div>

            <div>
              <strong>{profile?.diet || diet} preference</strong>
              <span>
                Budget: {money(profile?.budget ?? budget)}
              </span>
            </div>
          </div>

          <p>Ordering made thoughtful.</p>
        </div>
      </aside>

      {/* PROFILE PANEL */}
      {showProfile && (
        <div
          className="profile-overlay"
          onClick={() => {
            if (savingProfile) return;
            setShowProfile(false);
            setProfileEditMode(false);
            setError("");
          }}
        >
          <section
            className="profile-panel"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="profile-panel-header">
              <div>
                <p className="eyebrow">YOUR ACCOUNT</p>
                <h2>Profile & Preferences</h2>
              </div>

              <button
                className="icon-button"
                disabled={savingProfile}
                onClick={() => {
                  setShowProfile(false);
                  setProfileEditMode(false);
                  setError("");
                }}
                title="Close profile"
              >
                <X size={19} />
              </button>
            </div>

            <div className="profile-panel-content">
              <div className="profile-large-avatar">
                <User size={30} />
              </div>

              {!profileEditMode ? (
                <>
                  <div className="profile-detail">
                    <span>City</span>
                    <strong>{profile?.city || city}</strong>
                  </div>

                  <div className="profile-detail">
                    <span>Dietary preference</span>
                    <strong>{profile?.diet || diet}</strong>
                  </div>

                  <div className="profile-detail">
                    <span>Default budget</span>
                    <strong>
                      {money(profile?.budget ?? budget)}
                    </strong>
                  </div>

                  <div className="profile-detail">
                    <span>Allergens to avoid</span>
                    <strong>
                      {Array.isArray(profile?.allergens)
                        ? profile.allergens.join(", ") || "None specified"
                        : profile?.allergens || "None specified"}
                    </strong>
                  </div>

                  <div className="profile-detail">
                    <span>Delivery address</span>
                    <strong>
                      {profile?.address || address || "Not provided"}
                    </strong>
                  </div>

                  <button
                    className="primary-button profile-edit-button"
                    onClick={() => {
                      setError("");
                      setProfileEditMode(true);
                    }}
                  >
                    <Pencil size={16} />
                    Edit preferences
                  </button>
                </>
              ) : (
                <form
                  className="profile-edit-form"
                  onSubmit={saveProfile}
                >
                  <label>
                    City
                    <input
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      required
                    />
                  </label>

                  <label>
                    Dietary preference
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value)}
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="eggetarian">Eggetarian</option>
                      <option value="nonveg">Non-vegetarian</option>
                    </select>
                  </label>

                  <label>
                    Default budget (₹)
                    <input
                      type="number"
                      min="1"
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      required
                    />
                  </label>

                  <label>
                    Allergens (comma separated)
                    <input
                      value={allergens}
                      onChange={(e) => setAllergens(e.target.value)}
                      placeholder="e.g. peanut, dairy"
                    />
                  </label>

                  <label>
                    Delivery address
                    <textarea
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder="Enter your delivery address"
                    />
                  </label>

                  {error && (
                    <p className="error-message">{error}</p>
                  )}

                  <div className="profile-edit-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={cancelProfileEdit}
                      disabled={savingProfile}
                    >
                      Cancel
                    </button>

                    <button
                      type="submit"
                      className="primary-button"
                      disabled={savingProfile}
                    >
                      <Save size={16} />
                      {savingProfile
                        ? "Saving..."
                        : "Save preferences"}
                    </button>
                  </div>
                </form>
              )}
            </div>

            <div className="profile-panel-footer">
              <ShieldCheck size={15} />
              <span>
                Your preferences help Genie filter food recommendations.
              </span>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}

export default App;
