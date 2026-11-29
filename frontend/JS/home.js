// Optional: Set window.BACKEND_URL before loading this script if your Flask backend is hosted separately
// e.g. window.BACKEND_URL = "https://your-flask-backend.onrender.com";
const API_BASE_URL = (window.BACKEND_URL || "").replace(/\/+$/, "");

const LOCAL_COURSES = [
    { name: "MSCIT", duration: "3 Months", fees: "₹5000", desc: "Maharashtra State Certificate in Information Technology covering computer fundamentals, MS Office, and digital literacy." },
    { name: "Computer Typing", duration: "6 Months", fees: "₹7000", desc: "Government-recognized English & Marathi typing speed and accuracy training." },
    { name: "Tally with GST", duration: "3 Months", fees: "₹4000", desc: "Practical accounting, inventory, voucher entry, and GST billing/filing with Tally." },
    { name: "Advance Excel", duration: "3 Months", fees: "₹5000", desc: "Formulas, pivot tables, dashboards, data analysis, and office automation." }
];

const LOCAL_BATCH_TIMINGS = [
    "7:00 AM - 8:30 AM (Morning)",
    "8:30 AM - 10:00 AM (Morning)",
    "10:00 AM - 11:30 AM (Morning)",
    "11:30 AM - 1:00 PM (Noon)",
    "1:00 PM - 2:30 PM (Afternoon)",
    "2:30 PM - 4:00 PM (Afternoon)",
    "4:00 PM - 5:30 PM (Evening)",
    "5:30 PM - 7:00 PM (Evening)",
    "7:00 PM - 8:30 PM (Night)",
    "8:00 PM - 9:30 PM (Night)"
];

function getBackendUrl(path) {
    return API_BASE_URL ? `${API_BASE_URL}${path}` : path;
}

document.addEventListener("DOMContentLoaded", function () {
    if (!API_BASE_URL) return;
    document.querySelectorAll("a[data-backend-route]").forEach((link) => {
        const route = link.getAttribute("data-backend-route");
        if (route) link.setAttribute("href", getBackendUrl(route));
    });
});

function toggleAdmissionChatbot() {
    const win = document.getElementById("admissionChatWindow");
    const toggler = document.querySelector(".chatbot-toggler");
    const label = document.getElementById("admissionChatLabel");
    win.classList.toggle("open");
    toggler.classList.toggle("active");
    label.style.display = win.classList.contains("open") ? "none" : "block";
}

function askAboutCourse(courseName) {
    if (!document.getElementById("admissionChatWindow").classList.contains("open")) {
        toggleAdmissionChatbot();
    }
    sendQuickAdmissionMsg("Tell me about " + courseName);
}

function sendQuickAdmissionMsg(text) {
    document.getElementById("admissionInput").value = text;
    sendAdmissionMsg();
}

function getLocalAdmissionReply(query) {
    const msg = query.toLowerCase();

    for (const c of LOCAL_COURSES) {
        const cname = c.name.toLowerCase();
        if (
            msg.includes(cname) ||
            (cname.includes("excel") && msg.includes("excel")) ||
            (cname.includes("typing") && msg.includes("typing")) ||
            (cname.includes("tally") && msg.includes("tally"))
        ) {
            return {
                reply: `**${c.name}**\n• Duration: ${c.duration}\n• Fees: ${c.fees}\n• Overview: ${c.desc}\n\nWould you like to submit an enquiry or register?`,
                action: "enquiry",
                action_label: "Submit Admission Enquiry",
                suggestions: ["What are the course fees?", "Show batch timings", "What documents are required?"]
            };
        }
    }

    if (msg.includes("timing") || msg.includes("batch") || msg.includes("hour") || msg.includes("schedule")) {
        return {
            reply: `**Batch Timings (Monday to Saturday):**\n${LOCAL_BATCH_TIMINGS.map((t) => "• " + t).join("\n")}\n\nSunday Closed.`,
            suggestions: ["What courses are available?", "What documents are required?", "I want admission"]
        };
    }

    if (msg.includes("document") || msg.includes("required") || msg.includes("id proof")) {
        return {
            reply: "**Required Documents for Admission:**\n• Aadhaar Card Copy\n• 2 Recent Passport-size Photographs\n• Previous Marksheet or School/College ID Card\n• Residential Address Proof",
            action: "enquiry",
            action_label: "Submit Admission Enquiry",
            suggestions: ["What courses are available?", "Show batch timings"]
        };
    }

    if (msg.includes("fee") || msg.includes("price") || msg.includes("cost")) {
        return {
            reply: `**Course Fee Structure:**\n${LOCAL_COURSES.map((c) => `• **${c.name}**: ${c.fees} (${c.duration})`).join("\n")}`,
            action: "enquiry",
            action_label: "Submit Admission Enquiry",
            suggestions: ["Show batch timings", "What documents are required?"]
        };
    }

    if (msg.includes("admission") || msg.includes("register") || msg.includes("enroll") || msg.includes("apply")) {
        return {
            reply: "**Admission Process:**\nYou can submit an enquiry right here or visit our center at Opp. State Bank of India, Pune-Nagar Highway, Kedgaon, Ahilyanagar.\n📞 +91 9370055057 / +91 9393909090",
            action: "enquiry",
            action_label: "Submit Admission Enquiry",
            suggestions: ["What courses are available?", "What documents are required?"]
        };
    }

    return {
        reply: `**Balaji Computer Education & Aditya Typing Institute**\nAvailable courses:\n${LOCAL_COURSES.map((c) => `• **${c.name}** — ${c.duration} (${c.fees})`).join("\n")}\n\n📍 Opp. SBI, Pune-Nagar Highway, Kedgaon, Ahilyanagar\n📞 +91 9370055057 / +91 9393909090`,
        action: "enquiry",
        action_label: "Submit Admission Enquiry",
        suggestions: ["What are the course fees?", "Show batch timings", "What documents are required?"]
    };
}

function renderBotReply(container, data) {
    const botBubble = document.createElement("div");
    botBubble.className = "chat-bubble bot";
    const formatted = data.reply
        .replace(/\*\*(.*?)\*\*/g, "<b>$1</b>")
        .replace(/\n/g, "<br/>");
    botBubble.innerHTML = formatted;

    if (data.action === "register") {
        const btn = document.createElement("a");
        btn.href = getBackendUrl(data.action_url || "/student/register");
        btn.className = "chat-action-btn";
        btn.innerText = "📝 " + (data.action_label || "Register as Student");
        botBubble.appendChild(document.createElement("br"));
        botBubble.appendChild(btn);
    } else if (data.action === "enquiry") {
        const btn = document.createElement("button");
        btn.className = "chat-action-btn";
        btn.innerText = "✉️ " + (data.action_label || "Submit Admission Enquiry");
        btn.onclick = openEnquiryModal;
        botBubble.appendChild(document.createElement("br"));
        botBubble.appendChild(btn);
    }

    container.appendChild(botBubble);
    container.scrollTop = container.scrollHeight;

    if (data.suggestions && data.suggestions.length > 0) {
        const sugBox = document.getElementById("admissionSuggestions");
        sugBox.innerHTML = "";
        data.suggestions.forEach((s) => {
            const btn = document.createElement("button");
            btn.className = "suggestion-chip";
            btn.innerText = s;
            btn.onclick = () => sendQuickAdmissionMsg(s);
            sugBox.appendChild(btn);
        });
    }
}

async function sendAdmissionMsg() {
    const input = document.getElementById("admissionInput");
    const query = input.value.trim();
    if (!query) return;

    const container = document.getElementById("admissionChatMessages");

    const userBubble = document.createElement("div");
    userBubble.className = "chat-bubble user";
    userBubble.innerText = query;
    container.appendChild(userBubble);
    input.value = "";
    container.scrollTop = container.scrollHeight;

    const typingBubble = document.createElement("div");
    typingBubble.className = "chat-bubble bot";
    typingBubble.innerHTML = '<div class="typing-dots"><div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div></div>';
    container.appendChild(typingBubble);
    container.scrollTop = container.scrollHeight;

    try {
        const res = await fetch(getBackendUrl("/api/chat/admission"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message: query })
        });
        const contentType = res.headers.get("content-type") || "";
        if (!res.ok || !contentType.includes("application/json")) {
            throw new Error("Backend unavailable");
        }
        const data = await res.json();
        container.removeChild(typingBubble);
        renderBotReply(container, data);
    } catch (_err) {
        container.removeChild(typingBubble);
        renderBotReply(container, getLocalAdmissionReply(query));
    }
}

function openEnquiryModal() {
    document.getElementById("enquiryModal").style.display = "flex";
}

function closeEnquiryModal() {
    document.getElementById("enquiryModal").style.display = "none";
}

async function submitEnquiry(e) {
    e.preventDefault();
    const btn = document.getElementById("enqSubmitBtn");
    btn.innerText = "Submitting...";
    btn.disabled = true;

    const payload = {
        name: document.getElementById("enqName").value,
        mobile: document.getElementById("enqMobile").value,
        email: document.getElementById("enqEmail").value,
        course_name: document.getElementById("enqCourse").value,
        message: document.getElementById("enqMessage").value
    };

    try {
        const res = await fetch(getBackendUrl("/api/admission/enquiry"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const contentType = res.headers.get("content-type") || "";
        if (!res.ok || !contentType.includes("application/json")) {
            throw new Error("Backend unavailable");
        }
        const data = await res.json();
        if (data.success) {
            alert("Thank you! Your admission enquiry has been submitted. Our counselor will contact you shortly.");
            closeEnquiryModal();
            document.getElementById("enquiryForm").reset();
        } else {
            alert("Error: " + (data.error || "Submission failed"));
        }
    } catch (_err) {
        alert("Enquiry noted! Note: The Flask backend server is not connected to this static preview. Please contact +91 9370055057 or balajicomputer.kedgaon@gmail.com for immediate admission assistance.");
        closeEnquiryModal();
    } finally {
        btn.innerText = "Submit Enquiry";
        btn.disabled = false;
    }
}
