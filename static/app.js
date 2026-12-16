(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const HERO_BOOKS_PER_PAGE = 3;
  const HERO_ROTATION_MS = 90_000;
  const state = {
    csrf: '', user: null, config: { payments_enabled: false, cod_enabled: true },
    books: [], cart: { items: [], item_count: 0, subtotal: { inr: 0 } },
    query: '', genre: '', sort: 'relevance', page: 1, total: 0, loading: false,
    authMode: 'login', catalogRequest: 0,
    heroBooks: [], heroPage: 0, heroPageCount: 1, heroLoading: false, heroRevealTimer: 0,
  };

  const currency = (amount) => new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
  }).format(Number(amount || 0));

  const escapeHtml = (value = '') => String(value).replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);

  async function api(path, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = { ...(options.headers || {}) };
    if (options.body && typeof options.body !== 'string') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(options.body);
    }
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && state.csrf) {
      headers['X-CSRF-Token'] = state.csrf;
    }
    const response = await fetch(path, { credentials: 'same-origin', ...options, method, headers });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.detail || `Request failed (${response.status}).`);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function refreshCsrf() {
    const data = await api('/api/csrf');
    state.csrf = data.csrf_token;
  }

  function toast(message, type = 'success') {
    const node = document.createElement('div');
    node.className = `toast ${type === 'error' ? 'error' : ''}`;
    node.textContent = message;
    $('#toastRegion').append(node);
    window.setTimeout(() => {
      node.style.opacity = '0';
      node.style.transform = 'translateY(8px)';
      window.setTimeout(() => node.remove(), 250);
    }, 3200);
  }

  function showModal(id) {
    const modal = document.getElementById(id);
    if (!modal) return;
    modal.hidden = false;
    document.body.classList.add('body-lock');
    const focusable = modal.querySelector('input, button, textarea, select');
    if (focusable) window.setTimeout(() => focusable.focus(), 80);
  }

  function closeModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.hidden = true;
    if (!$('#cartDrawer').classList.contains('open') && !$$('.modal-backdrop').some((item) => !item.hidden)) {
      document.body.classList.remove('body-lock');
    }
  }

  function openCart() {
    $('#cartBackdrop').hidden = false;
    $('#cartDrawer').classList.add('open');
    $('#cartDrawer').setAttribute('aria-hidden', 'false');
    document.body.classList.add('body-lock');
    renderCart();
  }

  function closeCart() {
    $('#cartDrawer').classList.remove('open');
    $('#cartDrawer').setAttribute('aria-hidden', 'true');
    $('#cartBackdrop').hidden = true;
    if (!$$('.modal-backdrop').some((item) => !item.hidden)) document.body.classList.remove('body-lock');
  }

  function updateAccountUI() {
    const label = $('#accountLabel');
    if (state.user) {
      label.textContent = `Hi, ${state.user.full_name.split(' ')[0]}`;
      if (state.user.is_admin && !$('#adminNav')) {
        const button = document.createElement('button');
        button.id = 'adminNav'; button.className = 'nav-link'; button.type = 'button';
        button.textContent = 'Manage store';
        button.addEventListener('click', openAdmin);
        $('.desktop-nav').append(button);
        const mobile = document.createElement('button');
        mobile.id = 'mobileAdminNav'; mobile.type = 'button'; mobile.textContent = 'Manage store';
        mobile.addEventListener('click', () => { $('#mobileMenu').classList.remove('open'); openAdmin(); });
        $('#mobileMenu').append(mobile);
      }
    } else {
      label.textContent = 'Sign in';
      $('#adminNav')?.remove();
      $('#mobileAdminNav')?.remove();
    }
  }

  function renderBookCard(book, index) {
    const hasCover = Boolean(book.cover_url);
    const authors = (book.authors || []).slice(0, 2).join(', ') || 'Author details unavailable';
    const stockText = book.stock > 0 ? `${book.stock} available` : 'Out of stock';
    const coverBlock = hasCover
      ? `<img class="book-cover" src="${escapeHtml(book.cover_url)}" alt="Cover of ${escapeHtml(book.title)}" loading="lazy" referrerpolicy="no-referrer">`
      : '<span class="cover-unavailable">Original cover unavailable</span>';
    return `<article class="book-card" data-book-id="${book.id}" style="animation-delay:${Math.min(index * 35, 280)}ms">
      <div class="book-art-wrap" role="button" tabindex="0" aria-label="View ${escapeHtml(book.title)}" data-action="details">${coverBlock}<span class="book-tag">${book.first_publish_year || 'Classic'}</span><button class="book-quick" type="button" data-action="details" aria-label="Quick view">↗</button></div>
      <div class="book-meta"><div class="book-year">${book.first_publish_year ? `FIRST PUBLISHED ${book.first_publish_year}` : 'PUBLICATION YEAR UNLISTED'}</div><h3 class="book-title" data-action="details">${escapeHtml(book.title)}</h3><div class="book-author">${escapeHtml(authors)}</div>
      <p class="book-description">${escapeHtml(book.description || '')}</p>
      <div class="book-bottom"><div><div class="book-price">${currency(book.price.inr)}</div><div class="book-stock">${stockText}</div></div><button class="add-button" type="button" data-action="add" ${book.stock <= 0 ? 'disabled' : ''}><span>＋</span> Add to bag</button></div></div>
    </article>`;
  }

  function wireBookCards() {
    $$('.book-cover', $('#bookGrid')).forEach((img) => {
      img.addEventListener('error', () => {
        const unavailable = document.createElement('span');
        unavailable.className = 'cover-unavailable';
        unavailable.textContent = 'Original cover unavailable';
        img.replaceWith(unavailable);
      }, { once: true });
    });
  }

  async function loadHeroBooks(page = 1) {
    if (state.heroLoading) return;
    state.heroLoading = true;
    try {
      const params = new URLSearchParams({ page: String(page), limit: String(HERO_BOOKS_PER_PAGE) });
      const data = await api(`/api/books?${params}`);
      const books = data.books.filter((book) => book.cover_url).slice(0, HERO_BOOKS_PER_PAGE);
      const loadedBooks = await Promise.all(books.map((book) => new Promise((resolve) => {
        const image = new Image();
        image.onload = () => resolve(book);
        image.onerror = () => resolve(null);
        image.src = book.cover_url;
      })));
      const featuredBooks = loadedBooks.filter(Boolean);
      state.heroPage = page;
      state.heroPageCount = Math.max(1, Math.ceil(data.total / HERO_BOOKS_PER_PAGE));
      if (featuredBooks.length !== HERO_BOOKS_PER_PAGE) {
        console.warn('Featured books were not rotated because all three original covers must load.');
        return;
      }

      state.heroBooks = featuredBooks;
      $$('.hero-book', $('.hero-art')).forEach((button, index) => {
        const book = featuredBooks[index];
        const image = $('img', button);
        image.onerror = () => {
          button.disabled = true;
          console.error(`Could not load the original cover for "${book.title}".`);
        };
        image.src = book.cover_url;
        image.alt = '';
        button.dataset.bookId = String(book.id);
        button.setAttribute('aria-label', `View ${book.title} by ${(book.authors || []).join(', ') || 'Unknown author'}`);
        button.disabled = false;
      });

      const heroArt = $('.hero-art');
      heroArt.classList.remove('hero-books-changing');
      void heroArt.offsetWidth;
      heroArt.classList.add('hero-books-changing');
      window.clearTimeout(state.heroRevealTimer);
      state.heroRevealTimer = window.setTimeout(() => {
        heroArt.classList.remove('hero-books-changing');
      }, 900);
    } catch (error) {
      console.error('Could not load featured books:', error);
    } finally {
      state.heroLoading = false;
    }
  }

  function rotateHeroBooks() {
    const nextPage = state.heroPage >= state.heroPageCount ? 1 : state.heroPage + 1;
    loadHeroBooks(nextPage);
  }

  function renderBooks() {
    const grid = $('#bookGrid');
    grid.innerHTML = state.books.map(renderBookCard).join('');
    wireBookCards();
    $('#resultsLabel').textContent = state.total ? `${state.total.toLocaleString('en-IN')} titles found` : 'No titles found';
    $('#catalogStat').textContent = state.total ? `${state.total.toLocaleString('en-IN')}+` : '—';
    $('#loadMoreButton').hidden = state.books.length >= state.total || state.books.length === 0;
    $('#loadMoreButton').disabled = state.loading;
  }

  async function loadBooks(append = false) {
    const requestId = ++state.catalogRequest;
    if (!append) {
      state.page = 1;
      state.books = [];
      $('#bookGrid').innerHTML = '<div class="catalog-loading"><span class="loader"></span><span>Opening the vault…</span></div>';
      $('#catalogNotice').hidden = true;
    }
    state.loading = true;
    $('#catalogLoading').hidden = !append;
    $('#loadMoreButton').disabled = true;
    const params = new URLSearchParams({ query: state.query, genre: state.genre, sort: state.sort, page: String(append ? state.page + 1 : 1), limit: '24' });
    try {
      const data = await api(`/api/books?${params.toString()}`);
      if (requestId !== state.catalogRequest) return;
      state.page = data.page;
      state.total = data.total;
      state.books = append ? [...state.books, ...data.books] : data.books;
      if (data.notice) {
        $('#catalogNotice').textContent = data.notice;
        $('#catalogNotice').hidden = false;
      }
      renderBooks();
      if (!state.books.length) {
        $('#bookGrid').innerHTML = `<div class="orders-empty" style="grid-column:1/-1"><strong>No books on this page.</strong><br>Try a different search or genre.</div>`;
      }
    } catch (error) {
      if (requestId !== state.catalogRequest) return;
      $('#bookGrid').innerHTML = `<div class="orders-empty" style="grid-column:1/-1"><strong>We couldn't reach the catalogue.</strong><br>${escapeHtml(error.message)}<br><button class="button button-outline" id="retryCatalog" style="margin-top:15px">Try again ↻</button></div>`;
      $('#retryCatalog')?.addEventListener('click', () => loadBooks(false));
      $('#resultsLabel').textContent = 'Catalogue connection unavailable';
    } finally {
      if (requestId === state.catalogRequest) {
        state.loading = false;
        $('#catalogLoading').hidden = true;
        $('#loadMoreButton').disabled = false;
      }
    }
  }

  function animateFly(source) {
    const target = $('#cartTrigger');
    if (!source || !target || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const sourceRect = source.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const image = source.querySelector('img:not([hidden])');
    const clone = image ? image.cloneNode(true) : document.createElement('div');
    if (!image) {
      clone.textContent = '✳';
      clone.style.background = '#c9f36c';
      clone.style.color = '#19192d';
      clone.style.display = 'grid';
      clone.style.placeItems = 'center';
      clone.style.fontSize = '30px';
    }
    clone.className = 'book-fly';
    clone.style.left = `${sourceRect.left + sourceRect.width * .23}px`;
    clone.style.top = `${sourceRect.top + sourceRect.height * .14}px`;
    clone.style.width = `${Math.max(42, sourceRect.width * .54)}px`;
    clone.style.height = `${Math.max(72, sourceRect.height * .72)}px`;
    document.body.append(clone);
    const dx = targetRect.left + targetRect.width / 2 - (sourceRect.left + sourceRect.width * .5);
    const dy = targetRect.top + targetRect.height / 2 - (sourceRect.top + sourceRect.height * .5);
    const animation = clone.animate([
      { transform: 'translate(0,0) rotate(0deg) scale(1)', opacity: 1 },
      { transform: `translate(${dx * .55}px,${dy * .55 - 45}px) rotate(13deg) scale(.68)`, opacity: .95, offset: .62 },
      { transform: `translate(${dx}px,${dy}px) rotate(24deg) scale(.08)`, opacity: 0 },
    ], { duration: 720, easing: 'cubic-bezier(.22,.75,.23,1)' });
    animation.onfinish = () => clone.remove();
    $('#cartCount').classList.remove('bump');
    void $('#cartCount').offsetWidth;
    $('#cartCount').classList.add('bump');
  }

  async function addToCart(book, button) {
    if (!state.user) {
      showAuth('login');
      toast('Sign in to add books to your bag.', 'error');
      return;
    }
    const card = button.closest('.book-card');
    animateFly(card?.querySelector('.book-art-wrap'));
    button.disabled = true;
    try {
      const cart = await api('/api/cart/items', { method: 'POST', body: { book_id: book.id, quantity: 1 } });
      state.cart = cart;
      renderCartCount();
      toast('Added to your bag. A new chapter awaits.');
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  }

  function renderCartCount() {
    $('#cartCount').textContent = state.cart.item_count || 0;
    $('#drawerItemCount').textContent = `(${state.cart.item_count || 0})`;
  }

  function renderCart() {
    const items = state.cart.items || [];
    renderCartCount();
    $('#cartSubtotal').textContent = currency(state.cart.subtotal?.inr || 0);
    $('#cartSummary').hidden = items.length === 0;
    if (!items.length) {
      $('#cartItems').innerHTML = `<div class="cart-empty"><span>✳</span><h3>Your next read belongs here.</h3><p>Explore the catalogue and add a book to your bag.</p><button class="button button-outline" id="continueShopping">Discover books ↗</button></div>`;
      $('#continueShopping')?.addEventListener('click', () => { closeCart(); $('#discover').scrollIntoView({ behavior: 'smooth' }); });
      return;
    }
    $('#cartItems').innerHTML = items.map((line) => {
      const book = line.book;
      const cover = book.cover_url
        ? `<img src="${escapeHtml(book.cover_url.replace('-L.jpg', '-M.jpg'))}" alt="" onerror="this.style.visibility='hidden'">`
        : `<div class="cart-line-placeholder">${escapeHtml(book.title)}</div>`;
      return `<div class="cart-line" data-cart-line="${line.id}">${cover}<div><div class="cart-line-title">${escapeHtml(book.title)}</div><div class="cart-line-author">${escapeHtml((book.authors || []).slice(0, 1).join('') || 'Author unavailable')}</div><div class="cart-line-price">${currency(line.line_total.inr)}</div><div class="cart-line-controls"><button class="qty-button" data-qty="minus" aria-label="Decrease quantity">−</button><span class="qty-value">${line.quantity}</span><button class="qty-button" data-qty="plus" aria-label="Increase quantity">＋</button><button class="remove-line" data-qty="remove">Remove</button></div></div><strong class="cart-line-price">${currency(book.price.inr)}</strong></div>`;
    }).join('');
  }

  async function refreshCart() {
    try {
      state.cart = await api('/api/cart');
    } catch (_) {
      state.cart = { items: [], item_count: 0, subtotal: { inr: 0 } };
    }
    renderCart();
  }

  async function changeCartLine(lineId, action, quantity) {
    const line = state.cart.items.find((item) => item.id === lineId);
    if (!line) return;
    try {
      if (action === 'remove' || (action === 'minus' && line.quantity === 1)) {
        state.cart = await api(`/api/cart/items/${lineId}`, { method: 'DELETE' });
      } else {
        const next = action === 'plus' ? line.quantity + 1 : line.quantity - 1;
        state.cart = await api(`/api/cart/items/${lineId}`, { method: 'PATCH', body: { quantity: next } });
      }
      renderCart();
    } catch (error) {
      toast(error.message, 'error');
    }
  }

  function showAuth(mode = 'login') {
    state.authMode = mode;
    $('#authMessage').textContent = '';
    $('#authMessage').className = 'form-message';
    $('#authNameField').hidden = mode !== 'register';
    $('#authNameField input').required = mode === 'register';
    $$('.auth-tab').forEach((tab) => tab.classList.toggle('active', tab.dataset.authMode === mode));
    $('#authTitle').innerHTML = mode === 'login' ? 'Your next chapter<br><em>starts here.</em>' : 'Make room for<br><em>new stories.</em>';
    $('#authSubmit').innerHTML = mode === 'login' ? 'Sign in to LibriVault <span>↗</span>' : 'Create my account <span>↗</span>';
    $('#authForm input[name="password"]').setAttribute('autocomplete', mode === 'login' ? 'current-password' : 'new-password');
    showModal('authModal');
  }

  async function handleAuthSubmit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = $('#authSubmit');
    const message = $('#authMessage');
    const values = Object.fromEntries(new FormData(form).entries());
    submit.disabled = true;
    message.textContent = 'One moment…';
    message.className = 'form-message';
    try {
      const route = state.authMode === 'login' ? '/api/auth/login' : '/api/auth/register';
      const result = await api(route, { method: 'POST', body: values });
      state.user = result.user;
      await refreshCsrf();
      updateAccountUI();
      await refreshCart();
      closeModal('authModal');
      form.reset();
      toast(result.message || 'You are signed in.');
    } catch (error) {
      message.textContent = error.message;
      message.className = 'form-message';
    } finally {
      submit.disabled = false;
    }
  }

  async function showOrders() {
    if (!state.user) { showAuth('login'); return; }
    showModal('ordersModal');
    $('#ordersContent').innerHTML = '<div class="catalog-loading"><span class="loader"></span>Loading your orders…</div>';
    try {
      const data = await api('/api/orders');
      let markup = data.orders.length ? data.orders.map((order) => `<article class="order-card"><div class="order-top"><div><div class="order-ref">ORDER · ${escapeHtml(order.id.slice(0, 8).toUpperCase())}</div><div style="font-size:9px;color:#9997a5;margin-top:5px">${new Date(order.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}</div></div><span class="order-status ${escapeHtml(order.status)}">${escapeHtml(order.status.replaceAll('_', ' '))}</span></div><div class="order-products">${order.items.map((item) => `<div class="order-product"><strong>${escapeHtml(item.title)}</strong>${item.quantity} × ${currency(item.unit_price.inr)}</div>`).join('')}</div><div style="display:flex;justify-content:space-between;margin-top:13px;font-size:10px"><span style="color:#9694a0">${escapeHtml(order.payment_method.replaceAll('_', ' '))}</span><strong>${currency(order.total.inr)}</strong></div></article>`).join('') : '<div class="orders-empty">No orders just yet.<br>Your next favourite could be one click away.</div>';
      markup += `<div style="display:flex;justify-content:flex-end;margin-top:18px"><button class="text-button" id="signOutButton">Sign out</button></div>`;
      $('#ordersContent').innerHTML = markup;
      $('#signOutButton')?.addEventListener('click', signOut);
    } catch (error) {
      $('#ordersContent').innerHTML = `<div class="orders-empty">${escapeHtml(error.message)}</div>`;
    }
  }

  async function signOut() {
    try { await api('/api/auth/logout', { method: 'POST', body: {} }); } catch (_) { /* session may already be expired */ }
    state.user = null;
    state.cart = { items: [], item_count: 0, subtotal: { inr: 0 } };
    await refreshCsrf();
    updateAccountUI();
    renderCart();
    closeModal('ordersModal');
    toast('You have signed out. See you again soon.');
  }

  function openBookDetails(bookId) {
    const book = state.books.find((item) => item.id === bookId)
      || state.heroBooks.find((item) => item.id === bookId);
    if (!book) return;
    const cover = book.cover_url
      ? `<img src="${escapeHtml(book.cover_url)}" alt="Cover of ${escapeHtml(book.title)}">`
      : '<span class="cover-unavailable">Original cover unavailable</span>';
    $('#bookModalContent').innerHTML = `<div class="book-detail"><div class="book-detail-cover">${cover}</div><div class="book-detail-info"><div class="detail-year">${book.first_publish_year ? `FIRST PUBLISHED ${book.first_publish_year}` : 'PUBLICATION YEAR UNLISTED'}</div><h2 id="bookModalTitle">${escapeHtml(book.title)}</h2><div class="detail-author">by ${escapeHtml((book.authors || []).join(', ') || 'Unknown author')}</div><p class="book-detail-description">${escapeHtml(book.description || '')}</p><div class="book-price">${currency(book.price.inr)}</div><div class="detail-subjects">${(book.subjects || []).slice(0, 5).map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}</div><div style="font-size:9px;color:#9694a0">${book.stock > 0 ? `${book.stock} copies listed in store inventory` : 'Currently out of stock'}</div><a class="detail-source" href="${escapeHtml(book.source_url)}" target="_blank" rel="noreferrer">View bibliographic record at Open Library ↗</a><div class="detail-price-row"><strong>${currency(book.price.inr)}</strong><button class="button button-dark" id="detailAddButton" ${book.stock <= 0 ? 'disabled' : ''}>Add to bag <span>↗</span></button></div></div></div>`;
    const coverImage = $('.book-detail-cover img', $('#bookModalContent'));
    coverImage?.addEventListener('error', () => {
      const unavailable = document.createElement('span');
      unavailable.className = 'cover-unavailable';
      unavailable.textContent = 'Original cover unavailable';
      coverImage.replaceWith(unavailable);
    }, { once: true });
    $('#detailAddButton')?.addEventListener('click', (event) => { animateFly($('#bookModal .book-detail-cover')); addToCart(book, event.currentTarget); });
    showModal('bookModal');
  }

  function shippingFromForm() {
    const values = Object.fromEntries(new FormData($('#checkoutForm')).entries());
    const required = ['full_name', 'email', 'phone', 'postal_code', 'address', 'city', 'state'];
    for (const key of required) {
      if (!String(values[key] || '').trim()) throw new Error('Please complete every delivery field.');
    }
    return values;
  }

  async function loadRazorpayScript() {
    if (window.Razorpay) return true;
    return new Promise((resolve) => {
      const script = document.createElement('script');
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = () => resolve(true);
      script.onerror = () => resolve(false);
      document.head.append(script);
    });
  }

  async function payOnline() {
    const button = $('#payOnlineButton');
    const message = $('#checkoutMessage');
    try {
      const shipping = shippingFromForm();
      button.disabled = true;
      button.textContent = 'Preparing secure checkout…';
      message.textContent = '';
      const checkout = await api('/api/checkout/razorpay', { method: 'POST', body: { shipping } });
      const loaded = await loadRazorpayScript();
      if (!loaded) throw new Error('Secure checkout could not load. Check your connection and try again.');
      const gateway = new window.Razorpay({
        key: checkout.key_id,
        amount: checkout.amount,
        currency: checkout.currency,
        name: checkout.brand,
        description: 'Your LibriVault book order',
        order_id: checkout.gateway_order_id,
        prefill: checkout.customer,
        theme: { color: '#19192d' },
        handler: async (response) => {
          try {
            const verified = await api('/api/checkout/razorpay/verify', {
              method: 'POST', body: {
                order_id: checkout.order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature,
              },
            });
            closeModal('checkoutModal');
            closeCart();
            await refreshCart();
            toast(verified.message || 'Payment successful. Your order is confirmed.');
            showOrders();
          } catch (error) {
            message.textContent = `${error.message} Please contact support with order reference ${checkout.order_id.slice(0, 8)}.`;
            message.className = 'form-message';
          }
        },
        modal: { ondismiss: () => { button.disabled = false; button.innerHTML = 'Pay securely online <span>↗</span>'; } },
      });
      gateway.on('payment.failed', (response) => {
        message.textContent = response.error?.description || 'Payment did not go through. Your cart is still available.';
        button.disabled = false;
        button.innerHTML = 'Pay securely online <span>↗</span>';
      });
      gateway.open();
    } catch (error) {
      message.textContent = error.message;
      button.disabled = false;
      button.innerHTML = 'Pay securely online <span>↗</span>';
    }
  }

  async function placeCodOrder() {
    const button = $('#codButton');
    const message = $('#checkoutMessage');
    try {
      const shipping = shippingFromForm();
      button.disabled = true;
      button.textContent = 'Placing your order…';
      const result = await api('/api/checkout/cod', { method: 'POST', body: { shipping } });
      closeModal('checkoutModal');
      closeCart();
      await refreshCart();
      toast(result.message || 'Your order has been placed.');
      showOrders();
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = 'Cash on Delivery';
    }
  }

  function openCheckout() {
    if (!state.user) { closeCart(); showAuth('login'); return; }
    if (!state.cart.items?.length) { toast('Your bag is waiting for a book.', 'error'); return; }
    $('#checkoutTotal').textContent = currency(state.cart.subtotal?.inr || 0);
    $('#checkoutMessage').textContent = '';
    const form = $('#checkoutForm');
    if (state.user) {
      form.elements.full_name.value = state.user.full_name || '';
      form.elements.email.value = state.user.email || '';
    }
    $('#payOnlineButton').hidden = !state.config.payments_enabled;
    $('#codButton').hidden = !state.config.cod_enabled;
    if (!state.config.payments_enabled && !state.config.cod_enabled) {
      $('#checkoutMessage').textContent = 'Checkout is not configured yet. Contact the store administrator.';
    }
    showModal('checkoutModal');
  }

  async function openAdmin() {
    if (!state.user?.is_admin) return;
    showModal('adminModal');
    await loadAdminCatalog();
  }

  async function loadAdminCatalog(query = '') {
    $('#adminCatalog').innerHTML = '<div class="catalog-loading"><span class="loader"></span>Loading catalogue…</div>';
    try {
      const params = new URLSearchParams({ query });
      const data = await api(`/api/admin/catalog?${params}`);
      $('#adminCatalog').innerHTML = `<div class="admin-head"><span>Book</span><span>Price (₹)</span><span>Stock</span><span></span></div>` + data.books.map((book) => `<div class="admin-row" data-admin-book="${book.id}"><div><div class="admin-book-name">${escapeHtml(book.title)}</div><div class="admin-book-year">${book.first_publish_year || 'Year unlisted'} · ${escapeHtml((book.authors || []).slice(0, 1).join(''))}</div></div><input class="admin-price" type="number" min="1" max="1000000" value="${book.price.inr}" aria-label="Store price in rupees"><input class="admin-stock" type="number" min="0" max="100000" value="${book.stock}" aria-label="Inventory quantity"><button type="button" data-save-admin>Save</button></div>`).join('');
      if (!data.books.length) $('#adminCatalog').innerHTML += '<div class="orders-empty">No catalogue books yet. Explore the live catalogue first.</div>';
    } catch (error) {
      $('#adminCatalog').innerHTML = `<div class="orders-empty">${escapeHtml(error.message)}</div>`;
    }
  }

  async function saveAdminBook(row) {
    const id = row.dataset.adminBook;
    const button = $('[data-save-admin]', row);
    button.disabled = true;
    try {
      const result = await api(`/api/admin/catalog/${id}`, {
        method: 'PATCH',
        body: { price_inr: Number($('.admin-price', row).value), stock: Number($('.admin-stock', row).value) },
      });
      toast(result.message);
      const cached = state.books.find((book) => book.id === Number(id));
      if (cached) { cached.price = result.book.price; cached.stock = result.book.stock; }
      renderBooks();
      await refreshCart();
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  }

  // Catalogue interactions
  $('#bookGrid').addEventListener('click', (event) => {
    const card = event.target.closest('.book-card');
    if (!card) return;
    const book = state.books.find((item) => item.id === Number(card.dataset.bookId));
    if (!book) return;
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (action === 'add') { event.stopPropagation(); addToCart(book, event.target.closest('button')); }
    else if (action === 'details' || event.target.closest('.book-title') || event.target.closest('.book-art-wrap')) openBookDetails(book.id);
  });
  $('#bookGrid').addEventListener('keydown', (event) => {
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('.book-art-wrap')) {
      event.preventDefault();
      const card = event.target.closest('.book-card');
      openBookDetails(Number(card.dataset.bookId));
    }
  });
  $$('.hero-book').forEach((button) => {
    button.addEventListener('click', () => openBookDetails(Number(button.dataset.bookId)));
  });
  $('#loadMoreButton').addEventListener('click', () => loadBooks(true));
  $('#sortSelect').addEventListener('change', (event) => { state.sort = event.target.value; loadBooks(false); });
  $('#genreChips').addEventListener('click', (event) => {
    const chip = event.target.closest('.genre-chip');
    if (!chip) return;
    state.genre = chip.dataset.genre;
    $$('.genre-chip').forEach((item) => item.classList.toggle('active', item === chip));
    loadBooks(false);
  });
  let searchTimer;
  $('#searchInput').addEventListener('input', (event) => {
    window.clearTimeout(searchTimer);
    state.query = event.target.value.trim();
    searchTimer = window.setTimeout(() => loadBooks(false), 350);
  });
  $('#searchInput').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { window.clearTimeout(searchTimer); state.query = event.target.value.trim(); loadBooks(false); }
  });

  // Header, drawers and modals
  $('#cartTrigger').addEventListener('click', openCart);
  $('#closeCart').addEventListener('click', closeCart);
  $('#cartBackdrop').addEventListener('click', closeCart);
  $('#keepBrowsing').addEventListener('click', closeCart);
  $('#checkoutButton').addEventListener('click', openCheckout);
  $('#payOnlineButton').addEventListener('click', payOnline);
  $('#codButton').addEventListener('click', placeCodOrder);
  $('#accountTrigger').addEventListener('click', () => state.user ? showOrders() : showAuth('login'));
  $('#ordersNav').addEventListener('click', showOrders);
  $('#mobileOrders').addEventListener('click', () => { $('#mobileMenu').classList.remove('open'); showOrders(); });
  $('#mobileMenuButton').addEventListener('click', () => $('#mobileMenu').classList.toggle('open'));
  $('#mobileMenu').querySelectorAll('a').forEach((link) => link.addEventListener('click', () => $('#mobileMenu').classList.remove('open')));
  $$('.auth-tab').forEach((tab) => tab.addEventListener('click', () => showAuth(tab.dataset.authMode)));
  $('#authForm').addEventListener('submit', handleAuthSubmit);
  $$('[data-close]').forEach((button) => button.addEventListener('click', () => closeModal(button.dataset.close)));
  $$('.modal-backdrop').forEach((backdrop) => backdrop.addEventListener('click', (event) => {
    if (event.target === backdrop) closeModal(backdrop.id);
  }));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeCart();
      $$('.modal-backdrop').forEach((modal) => { if (!modal.hidden) closeModal(modal.id); });
      $('#mobileMenu').classList.remove('open');
    }
  });
  $('#cartItems').addEventListener('click', (event) => {
    const button = event.target.closest('[data-qty]');
    if (!button) return;
    const row = button.closest('[data-cart-line]');
    changeCartLine(Number(row.dataset.cartLine), button.dataset.qty);
  });
  $('#adminCatalog').addEventListener('click', (event) => {
    const button = event.target.closest('[data-save-admin]');
    if (button) saveAdminBook(button.closest('.admin-row'));
  });
  let adminSearchTimer;
  $('#adminSearch').addEventListener('input', (event) => {
    window.clearTimeout(adminSearchTimer);
    adminSearchTimer = window.setTimeout(() => loadAdminCatalog(event.target.value.trim()), 250);
  });

  async function init() {
    $('#currentYear').textContent = new Date().getFullYear();
    try {
      await refreshCsrf();
      state.config = await api('/api/config');
      const auth = await api('/api/auth/me');
      state.user = auth.user;
      updateAccountUI();
      await refreshCart();
    } catch (error) {
      console.warn('LibriVault initialisation:', error.message);
    }
    await Promise.all([loadBooks(false), loadHeroBooks(1)]);
    window.setInterval(rotateHeroBooks, HERO_ROTATION_MS);
  }

  init();
})();
