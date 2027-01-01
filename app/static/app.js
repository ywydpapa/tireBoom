const $ = (selector) => document.querySelector(selector);
const brandSelect = $("#brand-select");
const modelSelect = $("#model-select");
const regionSelect = $("#region-select");
const frontCount = $("#front-count");
const rearCount = $("#rear-count");
const frontSizeSelect = $("#front-size-select");
const rearSizeSelect = $("#rear-size-select");
const authDialog = $("#auth-dialog");
let selectedOffer = null;
let cameraStream = null;
let scanFrame = null;

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail || "요청을 처리하지 못했습니다.");
  return payload;
}

async function loadBrands(selectedBrand = "") {
  const brands = await requestJson("/api/brands");
  brandSelect.replaceChildren(new Option("브랜드 선택", ""));
  for (const brand of brands) brandSelect.add(new Option(brand, brand));
  brandSelect.value = selectedBrand;
}

brandSelect.addEventListener("change", async () => {
  await loadModels(brandSelect.value);
});

function formatTireSizeLabel(frontSize, rearSize) {
  if (!rearSize || frontSize === rearSize) return frontSize;
  return `앞 ${frontSize} · 뒤 ${rearSize}`;
}

async function loadModels(brand, selectedModel = "", selectedSize = "", selectedRearSize = "") {
  modelSelect.replaceChildren(new Option("모델 선택", ""));
  modelSelect.disabled = !brand;
  $("#size-note").textContent = "차량 모델을 선택하면 타이어 사이즈를 확인할 수 있어요.";
  if (!brand) return;
  try {
    const models = await requestJson(`/api/models?brand=${encodeURIComponent(brand)}`);
    for (const vehicle of models) {
      const frontSize = vehicle.tire_size || "";
      const rearSize = vehicle.rear_tire_size || frontSize;
      const label = frontSize
        ? `${vehicle.model} · ${formatTireSizeLabel(frontSize, rearSize)}`
        : vehicle.model;
      const option = new Option(label, JSON.stringify([vehicle.model, frontSize, rearSize]));
      option.dataset.model = vehicle.model;
      option.dataset.tireSize = frontSize;
      option.dataset.rearTireSize = rearSize;
      modelSelect.add(option);
    }
    modelSelect.disabled = false;
    if (selectedModel) {
      const targetSize = selectedSize || "";
      const targetRearSize = selectedRearSize || targetSize;
      const selected = [...modelSelect.options].find(
        (option) =>
          option.dataset.model === selectedModel
          && option.dataset.tireSize === targetSize
          && option.dataset.rearTireSize === targetRearSize,
      );
      if (selected) modelSelect.value = selected.value;
      modelSelect.dispatchEvent(new Event("change"));
    }
  } catch (error) {
    $("#search-message").textContent = error.message;
  }
}

modelSelect.addEventListener("change", () => {
  const option = modelSelect.selectedOptions[0];
  if (option?.dataset.tireSize) {
    frontSizeSelect.value = option.dataset.tireSize;
    rearSizeSelect.value = option.dataset.rearTireSize || option.dataset.tireSize;
    $("#size-note").textContent = `권장 타이어 사이즈: ${formatTireSizeLabel(option.dataset.tireSize, option.dataset.rearTireSize)}`;
  } else if (option?.dataset.model) {
    frontSizeSelect.value = "";
    rearSizeSelect.value = "";
    $("#size-note").textContent = "앞·뒤 타이어 사이즈를 직접 선택해 주세요.";
  } else {
    $("#size-note").textContent = "차량 모델을 선택하면 타이어 사이즈를 확인할 수 있어요.";
  }
});

$("#search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#search-message").textContent = "";
  if (Number(frontCount.value) + Number(rearCount.value) === 0) {
    $("#search-message").textContent = "교체할 타이어 수량을 하나 이상 선택해 주세요.";
    return;
  }
  const frontSize = frontSizeSelect.value;
  const rearSize = rearSizeSelect.value || frontSize;
  if (!frontSize) {
    $("#search-message").textContent = "타이어 사이즈를 선택해 주세요.";
    return;
  }
  const query = new URLSearchParams({
    brand: brandSelect.value,
    model: modelSelect.selectedOptions[0].dataset.model,
    tire_size: frontSize,
    rear_tire_size: rearSize,
    region: regionSelect.value,
    front_count: frontCount.value,
    rear_count: rearCount.value,
  });
  const submitButton = $(".search-button");
  submitButton.disabled = true;
  submitButton.textContent = "매장 찾는 중…";
  try {
    const offers = await requestJson(`/api/tires?${query}`);
    renderOffers(offers);
  } catch (error) {
    $("#offer-grid").replaceChildren();
    $("#results-heading").hidden = true;
    $("#search-message").textContent = error.message;
  } finally {
    submitButton.disabled = false;
    submitButton.innerHTML = '가격 비교하기 <span aria-hidden="true">↗</span>';
  }
});

function renderOffers(offers) {
  const container = $("#offer-grid");
  container.replaceChildren();
  $("#results-heading").hidden = false;
  $("#results-count").textContent = `${offers.length}개 상품`;
  if (!offers.length) {
    $("#search-message").textContent = "선택한 지역에 등록된 매장 또는 타이어 상품이 없습니다. 관리자 메뉴에서 먼저 등록해 주세요.";
    return;
  }
  $("#search-message").textContent = "";
  for (const offer of offers) {
    const card = document.createElement("article");
    card.className = `offer-card${offer.highlight ? " recommended" : ""}`;
    if (offer.highlight) {
      const badge = document.createElement("span");
      badge.className = "offer-badge";
      badge.textContent = "인기 타이어";
      card.append(badge);
    }
    const tireBrand = document.createElement("span");
    tireBrand.className = "tire-brand";
    tireBrand.textContent = offer.tire_brand;
    const title = document.createElement("h4");
    title.textContent = offer.tire_name;
    const size = document.createElement("p");
    size.className = "tire-size";
    size.textContent = `${formatTireSizeLabel(offer.tire_size, offer.rear_tire_size)} · 앞 ${offer.front_count}개 / 뒤 ${offer.rear_count}개`;
    const price = document.createElement("div");
    price.className = "offer-price";
    price.textContent = `${offer.total_price.toLocaleString("ko-KR")}원`;
    const priceNote = document.createElement("small");
    priceNote.textContent = offer.price_label || "총 장착 예상가";
    price.append(priceNote);
    const install = document.createElement("p");
    install.className = "install-note";
    install.textContent = "✓ 장착비 포함 · 매장 확인";
    const shop = document.createElement("div");
    shop.className = "shop-line";
    const shopName = document.createElement("strong");
    shopName.textContent = `${offer.shop_name} · ★ ${offer.rating.toFixed(1)}`;
    const address = document.createElement("span");
    address.textContent = offer.address;
    shop.append(shopName, address);
    const reserveButton = document.createElement("button");
    reserveButton.className = "button button-dark";
    reserveButton.type = "button";
    reserveButton.textContent = "이 매장 예약하기  ↗";
    reserveButton.addEventListener("click", () => openBooking(offer));
    card.append(tireBrand, title, size, price, install, shop, reserveButton);
    container.append(card);
  }
}

function openBooking(offer) {
  selectedOffer = offer;
  $("#booking-shop-id").value = offer.shop_id;
  $("#booking-tire-name").value = `${offer.tire_brand} ${offer.tire_name}`;
  $("#booking-tire-size").value = offer.tire_size;
  $("#booking-rear-tire-size").value = offer.rear_tire_size || offer.tire_size;
  $("#booking-summary").textContent = `${brandSelect.value} ${modelSelect.selectedOptions[0].dataset.model} · ${offer.shop_name} · ${offer.tire_brand} ${offer.tire_name} (${formatTireSizeLabel(offer.tire_size, offer.rear_tire_size)}) · ${offer.total_price.toLocaleString("ko-KR")}원`;
  const today = new Date();
  const localToday = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  $("#booking-date").min = localToday;
  $("#booking-date").value = localToday;
  $("#booking-message").textContent = "";
  $("#reservation-result").hidden = true;
  $("#booking").hidden = false;
  $("#booking").scrollIntoView({ behavior: "smooth", block: "center" });
}

$("#booking-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedOffer) return;
  $("#booking-message").textContent = "";
  const formData = {
    customer_name: $("#booking-name").value.trim(),
    phone: $("#booking-phone").value.trim(),
    shop_id: Number($("#booking-shop-id").value),
    brand: brandSelect.value,
    model: modelSelect.selectedOptions[0].dataset.model,
    tire_name: $("#booking-tire-name").value,
    tire_size: $("#booking-tire-size").value,
    rear_tire_size: $("#booking-rear-tire-size").value,
    front_count: selectedOffer.front_count,
    rear_count: selectedOffer.rear_count,
    appointment_date: $("#booking-date").value,
  };
  try {
    const reservation = await requestJson("/api/reservations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formData),
    });
    $("#reservation-qr").src = reservation.qr_url;
    $("#reservation-id-text").textContent = `예약번호: ${reservation.id}`;
    $("#review-reservation-id").value = reservation.id;
    $("#reservation-result").hidden = false;
    $("#booking-message").style.color = "#d3f36b";
    $("#booking-message").textContent = `예약이 접수됐어요. 최종 예상가 ${reservation.total_price.toLocaleString("ko-KR")}원 · 방문 시 확인 QR을 매장에 보여주세요.`;
  } catch (error) {
    $("#booking-message").style.color = "#ffb5a1";
    $("#booking-message").textContent = error.message;
  }
});

$("#qr-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("#qr-text").value.trim();
  if (!text) return;
  const imageUrl = `/api/qr?text=${encodeURIComponent(text)}`;
  $("#qr-image").src = imageUrl;
  $("#qr-download").href = imageUrl;
  $("#qr-output").hidden = false;
  $("#qr-message").textContent = "QR 코드를 만들었어요.";
  $("#qr-message").style.color = "#62772f";
});

$("#qr-file").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  if (!file) return;
  $("#qr-read-result").textContent = "이미지를 확인하고 있어요…";
  const body = new FormData();
  body.append("file", file);
  try {
    const result = await requestJson("/api/qr/read", { method: "POST", body });
    showQrResults(result.results);
  } catch (error) {
    $("#qr-read-result").textContent = error.message;
  } finally {
    event.target.value = "";
  }
});

function showQrResults(results) {
  const output = $("#qr-read-result");
  output.replaceChildren();
  if (!results?.length) {
    output.textContent = "QR 코드를 찾지 못했어요.";
    return;
  }
  for (const result of results) {
    const item = document.createElement("p");
    item.textContent = result;
    output.append(item);
  }
}

$("#camera-start").addEventListener("click", async () => {
  const video = $("#camera-video");
  if (!("BarcodeDetector" in window)) {
    $("#qr-read-result").textContent = "현재 브라우저는 카메라 QR 스캔을 지원하지 않아요. 이미지를 선택해 읽어주세요.";
    return;
  }
  try {
    const detector = new BarcodeDetector({ formats: ["qr_code"] });
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    video.srcObject = cameraStream;
    video.hidden = false;
    await video.play();
    $("#camera-start").disabled = true;
    $("#camera-stop").disabled = false;
    $("#qr-read-result").textContent = "QR 코드를 카메라 화면에 맞춰주세요.";
    const scan = async () => {
      if (!cameraStream) return;
      try {
        const codes = await detector.detect(video);
        if (codes.length) {
          showQrResults(codes.map((code) => code.rawValue));
          stopCamera();
          return;
        }
      } catch {
        $("#qr-read-result").textContent = "카메라 화면을 읽지 못했습니다. 이미지 업로드를 이용해 주세요.";
        stopCamera();
        return;
      }
      scanFrame = window.requestAnimationFrame(scan);
    };
    scanFrame = window.requestAnimationFrame(scan);
  } catch (error) {
    $("#qr-read-result").textContent = error.name === "NotAllowedError"
      ? "카메라 사용 권한을 허용하거나 이미지 업로드를 이용해 주세요."
      : "카메라를 시작할 수 없습니다. HTTPS 또는 localhost 환경에서 다시 시도해 주세요.";
  }
});

function stopCamera() {
  if (scanFrame) window.cancelAnimationFrame(scanFrame);
  scanFrame = null;
  if (cameraStream) cameraStream.getTracks().forEach((track) => track.stop());
  cameraStream = null;
  $("#camera-video").srcObject = null;
  $("#camera-video").hidden = true;
  $("#camera-start").disabled = false;
  $("#camera-stop").disabled = true;
}

$("#camera-stop").addEventListener("click", stopCamera);

document.querySelectorAll(".check-list input").forEach((input) => {
  input.addEventListener("change", () => {
    const checked = document.querySelectorAll(".check-list input:checked").length;
    const result = $("#check-result");
    if (checked === 4) {
      result.textContent = "체크 항목은 모두 양호해요. 정기적인 공기압 점검도 잊지 마세요.";
      result.style.color = "#536c26";
    } else if (checked > 0) {
      result.textContent = "확인하지 않은 항목이 있어요. 이상이 느껴지면 가까운 매장에서 점검받으세요.";
      result.style.color = "#936122";
    } else {
      result.textContent = "체크 항목을 선택하면 결과를 알려드려요.";
    }
  });
});

$("#estimate-button").addEventListener("click", () => {
  const annualKm = Number($("#annual-mileage").value);
  const drivenKm = Number($("#driven-mileage").value);
  const estimatedLifeKm = 40000;
  const remainingKm = Math.max(0, estimatedLifeKm - drivenKm);
  const remainingMonths = annualKm ? Math.round((remainingKm / annualKm) * 12) : 0;
  const monthsText = remainingMonths >= 12
    ? `약 ${Math.floor(remainingMonths / 12)}년 ${remainingMonths % 12}개월`
    : `약 ${remainingMonths}개월`;
  $("#estimate-result").textContent = `참고 예상 잔여 거리 ${remainingKm.toLocaleString("ko-KR")}km · 현재 주행 기준 ${monthsText} 뒤 점검 권장`;
});

function showAccount(user) {
  const signedIn = Boolean(user);
  $("#auth-open").hidden = signedIn;
  $("#account-signed-in").hidden = !signedIn;
  $("#account-name").textContent = signedIn
    ? `${user.display_name}님${user.is_admin ? " · 관리자" : ""}`
    : "";
  $("#catalog").hidden = !user?.is_admin;
  if (user?.is_admin) {
    loadAdminShops().catch((error) => {
      $("#shop-message").style.color = "";
      $("#shop-message").textContent = error.message;
    });
    loadAdminTirePrices().catch((error) => {
      $("#tire-price-message").style.color = "";
      $("#tire-price-message").textContent = error.message;
    });
  } else {
    $("#shop-list").replaceChildren();
    $("#tire-price-list").replaceChildren();
    resetShopForm();
  }
}

function setAuthMode(mode) {
  const isLogin = mode === "login";
  $("#login-form").hidden = !isLogin;
  $("#register-form").hidden = isLogin;
  $("#login-tab").classList.toggle("active", isLogin);
  $("#register-tab").classList.toggle("active", !isLogin);
  $("#login-tab").setAttribute("aria-selected", String(isLogin));
  $("#register-tab").setAttribute("aria-selected", String(!isLogin));
  $("#auth-message").textContent = "";
}

$("#auth-open").addEventListener("click", () => {
  setAuthMode("login");
  authDialog.showModal();
});
$("#auth-close").addEventListener("click", () => authDialog.close());
$("#login-tab").addEventListener("click", () => setAuthMode("login"));
$("#register-tab").addEventListener("click", () => setAuthMode("register"));

async function submitAuthForm(event, endpoint) {
  event.preventDefault();
  $("#auth-message").textContent = "";
  const values = Object.fromEntries(new FormData(event.currentTarget).entries());
  try {
    const result = await requestJson(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    showAccount(result.user);
    authDialog.close();
    event.currentTarget.reset();
  } catch (error) {
    $("#auth-message").textContent = error.message;
  }
}

$("#login-form").addEventListener("submit", (event) => submitAuthForm(event, "/api/auth/login"));
$("#register-form").addEventListener("submit", (event) => submitAuthForm(event, "/api/auth/register"));

$("#logout-button").addEventListener("click", async () => {
  try {
    await requestJson("/api/auth/logout", { method: "POST" });
    showAccount(null);
  } catch (error) {
    $("#auth-message").textContent = error.message;
  }
});

$("#vehicle-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());
  if (!values.rear_tire_size?.trim()) delete values.rear_tire_size;
  $("#vehicle-message").textContent = "";
  try {
    const vehicle = await requestJson("/api/vehicles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    await loadBrands(vehicle.brand);
    await loadModels(vehicle.brand, vehicle.model, vehicle.tire_size, vehicle.rear_tire_size);
    form.reset();
    $("#vehicle-message").style.color = "#62772f";
    $("#vehicle-message").textContent = `${vehicle.brand} ${vehicle.model} · ${formatTireSizeLabel(vehicle.tire_size, vehicle.rear_tire_size)} 규격을 검색 카탈로그에 등록했어요.`;
  } catch (error) {
    $("#vehicle-message").style.color = "";
    $("#vehicle-message").textContent = error.message;
  }
});

$("#tire-product-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());
  values.unit_price = Number(values.unit_price);
  $("#tire-product-message").textContent = "";
  try {
    const product = await requestJson("/api/tire-products", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    form.reset();
    await loadAdminTireProducts();
    $("#tire-product-message").style.color = "#62772f";
    $("#tire-product-message").textContent = `${product.brand} ${product.name} 상품을 가격 비교 목록에 등록했어요.`;
  } catch (error) {
    $("#tire-product-message").style.color = "";
    $("#tire-product-message").textContent = error.message;
  }
});

function resetShopForm() {
  $("#shop-form").reset();
  $("#shop-id").value = "";
  $("#shop-rating").value = "4.8";
  $("#shop-review-count").value = "0";
  $("#shop-form-title").textContent = "판매점 등록";
  $("#shop-submit-button").innerHTML = '판매점 등록 <span aria-hidden="true">↗</span>';
  $("#shop-cancel-edit").hidden = true;
}

function startEditShop(shop) {
  $("#shop-id").value = shop.id;
  $("#shop-name").value = shop.name;
  $("#shop-region").value = shop.region;
  $("#shop-address").value = shop.address;
  $("#shop-rating").value = String(shop.rating);
  $("#shop-review-count").value = String(shop.review_count);
  $("#shop-form-title").textContent = "판매점 정보 수정";
  $("#shop-submit-button").innerHTML = '판매점 수정 저장 <span aria-hidden="true">↗</span>';
  $("#shop-cancel-edit").hidden = false;
  $("#shop-message").textContent = "";
}

async function loadAdminShops() {
  const container = $("#shop-list");
  $("#shop-count").textContent = "불러오는 중…";
  const shops = await requestJson("/api/shops");
  $("#shop-count").textContent = `${shops.length}개`;
  container.replaceChildren();
  if (!shops.length) {
    const empty = document.createElement("p");
    empty.className = "message";
    empty.style.color = "var(--muted)";
    empty.textContent = "등록된 판매점이 없습니다.";
    container.append(empty);
    return;
  }
  for (const shop of shops) {
    const item = document.createElement("div");
    item.className = "shop-item";
    const info = document.createElement("div");
    info.className = "shop-item-info";
    const title = document.createElement("strong");
    title.textContent = `[${shop.region}] ${shop.name} · ★ ${shop.rating.toFixed(1)} (${shop.review_count})`;
    const addr = document.createElement("small");
    addr.textContent = shop.address;
    info.append(title, addr);
    const actions = document.createElement("div");
    actions.className = "shop-item-actions";
    const qrLink = document.createElement("a");
    qrLink.href = `/api/shops/${shop.id}/qr`;
    qrLink.target = "_blank";
    qrLink.rel = "noopener";
    qrLink.className = "text-button";
    qrLink.textContent = "매장 QR";
    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "text-button";
    editBtn.textContent = "수정";
    editBtn.addEventListener("click", () => startEditShop(shop));
    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "text-button shop-delete-button";
    deleteBtn.textContent = "삭제";
    deleteBtn.addEventListener("click", async () => {
      $("#shop-message").textContent = "";
      try {
        await requestJson(`/api/shops/${shop.id}`, { method: "DELETE" });
        if (Number($("#shop-id").value) === shop.id) resetShopForm();
        await loadAdminShops();
        $("#shop-message").style.color = "#62772f";
        $("#shop-message").textContent = `${shop.name} 판매점을 삭제했어요.`;
      } catch (error) {
        $("#shop-message").style.color = "";
        $("#shop-message").textContent = error.message;
      }
    });
    actions.append(qrLink, editBtn, deleteBtn);
    item.append(info, actions);
    container.append(item);
  }
}

$("#shop-refresh").addEventListener("click", () => {
  $("#shop-message").textContent = "";
  loadAdminShops().catch((error) => {
    $("#shop-count").textContent = "";
    $("#shop-message").style.color = "";
    $("#shop-message").textContent = error.message;
  });
});

$("#shop-cancel-edit").addEventListener("click", () => {
  resetShopForm();
  $("#shop-message").textContent = "";
});

$("#shop-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const shopId = $("#shop-id").value;
  const payload = {
    name: $("#shop-name").value.trim(),
    region: $("#shop-region").value,
    address: $("#shop-address").value.trim(),
    rating: Number($("#shop-rating").value),
    review_count: Number($("#shop-review-count").value),
  };
  $("#shop-message").textContent = "";
  try {
    const method = shopId ? "PUT" : "POST";
    const endpoint = shopId ? `/api/shops/${shopId}` : "/api/shops";
    const saved = await requestJson(endpoint, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    resetShopForm();
    await loadAdminShops();
    $("#shop-message").style.color = "#62772f";
    $("#shop-message").textContent = shopId
      ? `${saved.name} 판매점 정보를 수정했어요.`
      : `${saved.name} 판매점을 등록했어요.`;
  } catch (error) {
    $("#shop-message").style.color = "";
    $("#shop-message").textContent = error.message;
  }
});

async function loadAdminTireProducts() {
  const products = await requestJson("/api/tire-products");
  const select = $("#price-product-select");
  const currentValue = select.value;
  select.replaceChildren(new Option("상품 선택", ""));
  for (const product of products) {
    select.add(new Option(`${product.brand} ${product.name}`, String(product.id)));
  }
  select.value = currentValue;
}

async function loadAdminTirePrices() {
  await loadAdminTireProducts();
  const container = $("#tire-price-list");
  $("#tire-price-count").textContent = "불러오는 중…";
  const prices = await requestJson("/api/tire-prices");
  $("#tire-price-count").textContent = `${prices.length}개`;
  container.replaceChildren();
  if (!prices.length) {
    const empty = document.createElement("p");
    empty.className = "message";
    empty.style.color = "var(--muted)";
    empty.textContent = "등록된 사이즈별 가격이 없습니다.";
    container.append(empty);
    return;
  }
  for (const item of prices) {
    const row = document.createElement("div");
    row.className = "shop-item";
    const info = document.createElement("div");
    info.className = "shop-item-info";
    const title = document.createElement("strong");
    title.textContent = `${item.brand} ${item.name} · ${item.tire_size}`;
    const detail = document.createElement("small");
    detail.textContent = `1개 ${item.unit_price.toLocaleString("ko-KR")}원 · 2개 ${item.set2_price.toLocaleString("ko-KR")}원 · 4개 ${item.set4_price.toLocaleString("ko-KR")}원`;
    info.append(title, detail);
    const actions = document.createElement("div");
    actions.className = "shop-item-actions";
    const qrLink = document.createElement("a");
    qrLink.href = `/api/shops/${shop.id}/qr`;
    qrLink.target = "_blank";
    qrLink.rel = "noopener";
    qrLink.className = "text-button";
    qrLink.textContent = "매장 QR";
    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "text-button";
    editBtn.textContent = "수정";
    editBtn.addEventListener("click", () => {
      $("#price-product-select").value = String(item.tire_product_id);
      $("#price-tire-size").value = item.tire_size;
      $("#price-unit").value = String(item.unit_price);
      $("#price-set2").value = String(item.set2_price);
      $("#price-set4").value = String(item.set4_price);
      $("#tire-price-message").textContent = "";
    });
    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "text-button shop-delete-button";
    deleteBtn.textContent = "삭제";
    deleteBtn.addEventListener("click", async () => {
      $("#tire-price-message").textContent = "";
      try {
        await requestJson(`/api/tire-prices/${item.id}`, { method: "DELETE" });
        await loadAdminTirePrices();
        $("#tire-price-message").style.color = "#62772f";
        $("#tire-price-message").textContent = `${item.brand} ${item.name} (${item.tire_size}) 가격을 삭제했어요.`;
      } catch (error) {
        $("#tire-price-message").style.color = "";
        $("#tire-price-message").textContent = error.message;
      }
    });
    actions.append(qrLink, editBtn, deleteBtn);
    row.append(info, actions);
    container.append(row);
  }
}

$("#price-unit").addEventListener("input", () => {
  const unit = Number($("#price-unit").value);
  if (!unit) return;
  if (!$("#price-set2").dataset.manual) $("#price-set2").value = String(unit * 2);
  if (!$("#price-set4").dataset.manual) $("#price-set4").value = String(unit * 4);
});
$("#price-set2").addEventListener("input", () => {
  $("#price-set2").dataset.manual = $("#price-set2").value ? "1" : "";
});
$("#price-set4").addEventListener("input", () => {
  $("#price-set4").dataset.manual = $("#price-set4").value ? "1" : "";
});

$("#tire-price-refresh").addEventListener("click", () => {
  $("#tire-price-message").textContent = "";
  loadAdminTirePrices().catch((error) => {
    $("#tire-price-count").textContent = "";
    $("#tire-price-message").style.color = "";
    $("#tire-price-message").textContent = error.message;
  });
});

$("#tire-price-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = {
    tire_product_id: Number($("#price-product-select").value),
    tire_size: $("#price-tire-size").value.trim(),
    unit_price: Number($("#price-unit").value),
    set2_price: Number($("#price-set2").value),
    set4_price: Number($("#price-set4").value),
  };
  $("#tire-price-message").textContent = "";
  try {
    const saved = await requestJson("/api/tire-prices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    $("#price-set2").dataset.manual = "";
    $("#price-set4").dataset.manual = "";
    $("#tire-price-form").reset();
    await loadAdminTirePrices();
    $("#tire-price-message").style.color = "#62772f";
    $("#tire-price-message").textContent = `${saved.brand} ${saved.name} (${saved.tire_size}) 가격을 저장했어요.`;
  } catch (error) {
    $("#tire-price-message").style.color = "";
    $("#tire-price-message").textContent = error.message;
  }
});

$("#go-review-button").addEventListener("click", () => {
  $("#review").scrollIntoView({ behavior: "smooth", block: "start" });
});

$("#review-qr-file").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  if (!file) return;
  $("#review-verify-message").style.color = "";
  $("#review-verify-message").textContent = "QR 이미지를 읽고 있어요…";
  const body = new FormData();
  body.append("file", file);
  try {
    const result = await requestJson("/api/qr/read", { method: "POST", body });
    if (result.results?.length) {
      $("#review-qr-code").value = result.results[0];
      $("#review-verify-message").style.color = "#62772f";
      $("#review-verify-message").textContent = "QR 코드를 읽었습니다. 'QR 일치 확인'을 눌러 주세요.";
    }
  } catch (error) {
    $("#review-verify-message").style.color = "";
    $("#review-verify-message").textContent = error.message;
  } finally {
    event.target.value = "";
  }
});

let verifiedReviewReservationId = "";
let verifiedReviewQrCode = "";

$("#review-verify-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const reservationId = $("#review-reservation-id").value.trim();
  const qrCode = $("#review-qr-code").value.trim();
  $("#review-verify-message").textContent = "";
  $("#review-submit-message").textContent = "";
  try {
    const result = await requestJson(`/api/reservations/${encodeURIComponent(reservationId)}/verify-qr`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ qr_code: qrCode }),
    });
    verifiedReviewReservationId = result.reservation_id;
    verifiedReviewQrCode = qrCode;
    $("#review-submit-form").hidden = false;
    $("#review-verify-message").style.color = "#62772f";
    $("#review-verify-message").textContent = `${result.shop_name} 방문 QR 인증이 완료됐습니다. 아래에서 평점과 후기를 작성해 주세요.`;
  } catch (error) {
    verifiedReviewReservationId = "";
    verifiedReviewQrCode = "";
    $("#review-submit-form").hidden = true;
    $("#review-verify-message").style.color = "";
    $("#review-verify-message").textContent = error.message;
  }
});

$("#review-submit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const reservationId = verifiedReviewReservationId || $("#review-reservation-id").value.trim();
  const payload = {
    qr_code: verifiedReviewQrCode || $("#review-qr-code").value.trim(),
    rating: Number($("#review-rating").value),
    comment: $("#review-comment").value.trim(),
  };
  $("#review-submit-message").textContent = "";
  try {
    const saved = await requestJson(`/api/reservations/${encodeURIComponent(reservationId)}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    $("#review-submit-form").reset();
    $("#review-submit-message").style.color = "#62772f";
    $("#review-submit-message").textContent = `${saved.shop_name}에 후기가 등록됐어요. (매장 평점 ★ ${saved.shop_rating.toFixed(1)} · 리뷰 ${saved.shop_review_count}개)`;
    await loadReviews();
    if (!$("#catalog").hidden) {
      await loadAdminShops();
    }
  } catch (error) {
    $("#review-submit-message").style.color = "";
    $("#review-submit-message").textContent = error.message;
  }
});

async function loadReviews() {
  const reviews = await requestJson("/api/reviews");
  $("#review-count").textContent = `${reviews.length}개`;
  const container = $("#review-list");
  container.replaceChildren();
  if (!reviews.length) {
    const empty = document.createElement("p");
    empty.className = "message";
    empty.style.color = "var(--muted)";
    empty.textContent = "아직 등록된 방문 후기가 없습니다.";
    container.append(empty);
    return;
  }
  for (const item of reviews) {
    const card = document.createElement("article");
    card.className = "review-item";
    const head = document.createElement("div");
    head.className = "review-item-head";
    const shop = document.createElement("strong");
    shop.textContent = item.shop_name;
    const stars = document.createElement("span");
    stars.className = "review-stars";
    stars.textContent = `${"★".repeat(item.rating)}${"☆".repeat(5 - item.rating)} (${item.rating})`;
    head.append(shop, stars);
    const meta = document.createElement("p");
    meta.className = "review-item-meta";
    meta.textContent = `${item.brand} ${item.model} · ${item.tire_name}`;
    const comment = document.createElement("p");
    comment.className = "review-item-comment";
    comment.textContent = item.comment;
    card.append(head, meta, comment);
    container.append(card);
  }
}

async function loadCatalogOptions() {
  const [carBrands, tireCompanies, tireSizes] = await Promise.all([
    requestJson("/api/car-brands"),
    requestJson("/api/tire-companies"),
    requestJson("/api/tire-sizes"),
  ]);
  $("#car-brand-list").replaceChildren(...carBrands.map((item) => new Option(item.name, item.name)));
  $("#tire-company-list").replaceChildren(...tireCompanies.map((name) => new Option(name, name)));
  $("#tire-size-list").replaceChildren(...tireSizes.map((item) => new Option(item.size, item.size)));

  const currentFront = frontSizeSelect.value;
  const currentRear = rearSizeSelect.value;
  frontSizeSelect.replaceChildren(new Option("사이즈 선택", ""));
  rearSizeSelect.replaceChildren(new Option("앞과 동일", ""));
  for (const item of tireSizes) {
    frontSizeSelect.add(new Option(item.size, item.size));
    rearSizeSelect.add(new Option(item.size, item.size));
  }
  frontSizeSelect.value = currentFront;
  rearSizeSelect.value = currentRear;
}

async function initializePage() {
  const [brandsResult, accountResult, catalogResult] = await Promise.allSettled([
    loadBrands(),
    requestJson("/api/auth/me"),
    loadCatalogOptions(),
    loadReviews(),
  ]);
  if (brandsResult.status === "rejected") {
    $("#search-message").textContent = brandsResult.reason?.message || "브랜드 목록을 불러오지 못했습니다.";
  } else if (catalogResult.status === "rejected") {
    $("#search-message").textContent = catalogResult.reason?.message || "카탈로그 옵션을 불러오지 못했습니다.";
  }
  if (accountResult.status === "fulfilled") {
    showAccount(accountResult.value.user);
  }
}

initializePage().catch((error) => {
  $("#search-message").textContent = error.message;
});
