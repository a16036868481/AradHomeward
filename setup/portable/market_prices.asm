; Copyright (c) 2026 eirros. All rights reserved.
.386
.model flat

EXTERN NativeStallFloor:PROC
EXTERN NativeStallBudget:PROC
PUBLIC StallMarketPrice
PUBLIC ReferencePrices

.code
StallMarketPrice PROC
    push eax
    push ecx
    push edx
    mov ecx, [ebp-1668h]            ; Item id from the permanent stall's stock plan
    call FindReferencePrice
    test eax, eax
    jz noReference
    mov esi, eax
    mov [ebp-180h], esi           ; Unit price used in the native stock budget
    pop edx
    pop ecx
    pop eax
    jmp NativeStallBudget
noReference:
    pop edx
    pop ecx
    pop eax
    cmp byte ptr [edi+3dh], 0
    mov [ebp-180h], esi
    jmp NativeStallFloor
StallMarketPrice ENDP

; ECX is the item id. EAX is the gold per unit, or zero for an unlisted id.
FindReferencePrice PROC
    push ebx
    push esi
    call locateTable
locateTable:
    pop edx
    add edx, (ReferencePrices - locateTable)
    mov esi, [edx]                 ; Exclusive upper index
    add edx, 4
    xor eax, eax                   ; Inclusive lower index
lookup:
    cmp eax, esi
    jae notFound
    lea ebx, [eax+esi]
    shr ebx, 1
    cmp ecx, [edx+ebx*8]
    jb lowerHalf
    ja upperHalf
    mov eax, [edx+ebx*8+4]
    jmp done
lowerHalf:
    mov esi, ebx
    jmp lookup
upperHalf:
    lea eax, [ebx+1]
    jmp lookup
notFound:
    xor eax, eax
done:
    pop esi
    pop ebx
    ret
FindReferencePrice ENDP

ReferencePrices LABEL BYTE
END
