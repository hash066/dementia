package com.sementia.caregiver.ui.screens

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.sementia.caregiver.domain.model.EventEnvelope
import com.sementia.caregiver.ui.HubViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

class TimelineViewModel(
    private val hub: HubViewModel,
) : ViewModel() {

    private val _events = MutableStateFlow<List<EventEnvelope>>(emptyList())
    val events: StateFlow<List<EventEnvelope>> = _events.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()

    /** Kept apart from [error], which the 5-second refresh clears. */
    private val _ackError = MutableStateFlow<String?>(null)
    val ackError: StateFlow<String?> = _ackError.asStateFlow()

    /** True while the hub is checking a PIN, so repeated taps do not use up PIN tries. */
    private val _ackSending = MutableStateFlow(false)
    val ackSending: StateFlow<Boolean> = _ackSending.asStateFlow()

    fun clearAckError() {
        _ackError.value = null
    }

    init {
        viewModelScope.launch {
            while (isActive) {
                if (hub.baseUrl.value != null) {
                    try {
                        _events.value = hub.fetchEvents()
                        _error.value = null
                    } catch (e: Exception) {
                        _error.value = e.message ?: "Failed to load events"
                    }
                } else {
                    _events.value = emptyList()
                }
                delay(5000)
            }
        }
    }

    fun acknowledge(event: EventEnvelope, pin: String, onSuccess: () -> Unit) {
        if (_ackSending.value) return
        _ackSending.value = true
        viewModelScope.launch {
            try {
                _ackError.value = null
                hub.acknowledgeEmergency(event.id, pin, note = "Acknowledged from caregiver app")
                onSuccess()
                _events.value = hub.fetchEvents()
            } catch (e: Exception) {
                _ackError.value = (e as? IllegalStateException)?.message
                    ?: "No answer from the hub. Check the emergency status before trying again."
            } finally {
                _ackSending.value = false
            }
        }
    }
}

class TimelineViewModelFactory(
    private val hub: HubViewModel,
) : ViewModelProvider.Factory {
    @Suppress("UNCHECKED_CAST")
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        if (!modelClass.isAssignableFrom(TimelineViewModel::class.java)) {
            error("Unknown ViewModel: ${modelClass.name}")
        }
        return TimelineViewModel(hub) as T
    }
}
